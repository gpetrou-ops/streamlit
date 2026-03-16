import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

import streamlit as st
import streamlit.components.v1 as st_components
from hioki import Config
from hioki.excel_io import read_template_metadata
from ui.streamlit_input import StreamlitInputProvider
from ui.streamlit_worker import StreamlitWorker
from ui.bricks_loader import BricksLoader
from mock_device import create_mock_device_for_gui
from ui.app_state import AppState
from hioki.utils import setup_logging
setup_logging()


st.set_page_config(page_title="Hioki Automation", layout="centered")

state = AppState.ensure_initialized(st.session_state)


def process_events(state: AppState):
    while not state.event_queue.empty():
        try:
            event = state.event_queue.get_nowait()
            event_type = event[0]
            
            if event_type == 'device_error':
                st.error(event[1])
                state.set_error()
            
            elif event_type == 'brick_selected':
                brick, cell_count = event[1], event[2]
                state.status = f"Selected {brick} with {cell_count} cells"
            
            elif event_type == 'probing':
                cell_id = event[1]
                state.start_probing(cell_id)
            
            elif event_type == 'captured':
                cell_id, ocv, acir = event[1], event[2], event[3]
                state.status = f"Captured: {cell_id}"
                state.live_ocv = ocv
                state.live_acir = acir
                state.capture_cell(cell_id, ocv, acir)
                if state.use_mock and state.mock_device is not None:
                    state.mock_device.set_probing(False)
                    state.is_probing = False
            
            elif event_type == 'timeout':
                cell_id = event[1]
                st.warning(f"Timeout for {cell_id}")
                state.mark_timeout(cell_id)
            
            elif event_type == 'live_feed':
                ocv, acir = event[1], event[2]
                state.update_live_feed(ocv, acir)
            
            elif event_type == 'complete':
                outliers = event[1]
                state.complete_measurement(outliers)
                if outliers:
                    st.success(f"Measurement complete. Outliers: {', '.join(outliers)}")
                else:
                    st.success("Measurement complete. No outliers found.")

            elif event_type == 'bricks_loaded':
                data = event[1]
                st.session_state["template_data"] = data
                state.available_bricks = data.brick_names
                if data.brick_names:
                    state.brick = data.brick_names[0]
                    load_cell_ids()
                else:
                    state.brick = ""
                    state.history_data = []
                state.bricks_loading = False

            elif event_type == 'bricks_error':
                st.error(f"Failed to load bricks: {event[1]}")
                state.available_bricks = []
                state.bricks_loading = False
        except Exception as e:
            st.error(f"Error processing event: {e}")


def start_loading_bricks(state: AppState):
    state.bricks_loading = True
    BricksLoader(state.config, state.template, state.event_queue).start()


def load_cell_ids():
    try:
        template_type = state.template
        brick_name = state.brick
        if not template_type or not brick_name:
            return

        if "template_data" not in st.session_state:
            template_file = state.config.template_files[template_type]
            st.session_state["template_data"] = read_template_metadata(template_file, f"{template_type} Cell IDs")

        cell_ids = st.session_state["template_data"].cell_ids_by_brick.get(brick_name, [])
        state.history_data = [{'Cell': cid, 'OCV': '', 'ACIR': ''} for cid in cell_ids]
    except Exception as e:
        import traceback
        st.error(f"Failed to load cell IDs: {e}\n{traceback.format_exc()}")


process_events(state)

if not state.available_bricks and not state.bricks_loading:
    start_loading_bricks(state)

left_col, right_col = st.columns([2.8, 2.2], gap="large")

with left_col:
    st.header("Configuration")
    col_sn, _ = st.columns([0.6, 0.4])
    with col_sn:
        sn = st.text_input("Scan module or enter SN", value=state.sn, key="sn_input")
        if not st.session_state.get("_sn_focused"):
            st.session_state["_sn_focused"] = True
            st_components.html(
                "<script>setTimeout(function(){window.parent.document.querySelectorAll('input')[0].focus();},200);</script>",
                height=0,
            )
        state.sn = sn

    col_brick, _ = st.columns([0.35, 0.65])
    with col_brick:
        if state.bricks_loading and not state.available_bricks:
            st.selectbox("Brick", ["Loading..."], disabled=True, key="brick_select")
        elif state.available_bricks:
            current_idx = state.available_bricks.index(state.brick) if state.brick in state.available_bricks else 0
            brick = st.selectbox("Brick", state.available_bricks, index=current_idx, key="brick_select")
            if brick != state.brick:
                state.brick = brick
                load_cell_ids()
                st.rerun()
        else:
            st.warning("No bricks available")

    col_template, _ = st.columns([0.3, 0.7])
    with col_template:
        from typing import cast, Literal
        _TEMPLATES = ["E1", "E3", "mock"]
        template = cast(Literal['E1', 'E3', 'mock'], st.selectbox("Template", _TEMPLATES, index=_TEMPLATES.index(state.template) if state.template in _TEMPLATES else 0, key="template_select"))
        if template != state.template:
            state.template = template
            # keep existing available_bricks until loader returns so user can still select a brick
            start_loading_bricks(state)
            st.rerun()

    col_port, _ = st.columns([0.3, 0.7])
    with col_port:
        current_port_num = int(state.config.com_port.replace("COM", "")) if state.config.com_port.startswith("COM") else 7
        port_num = st.number_input("COM Port", min_value=1, max_value=99, value=current_port_num, disabled=state.is_running, key="com_port_input")
        state.config.com_port = f"COM{port_num}"

    use_mock = st.checkbox("Use Mock Device", value=state.use_mock, disabled=state.is_running)
    state.use_mock = use_mock
    st.header("Controls")
    col_btn1, col_btn2, _ = st.columns([2, 2, 3])
    with col_btn1:
        if st.button("Start", disabled=state.is_running):
            if not state.brick:
                st.error("Please select a Brick")
            else:
                device = None
                if state.use_mock:
                    try:
                        device = create_mock_device_for_gui(random_seed=1)
                        state.mock_device = device
                        state.is_probing = False
                    except Exception as e:
                        st.error(f"Failed to create mock device: {e}")
                        device = None
                state.history_data = []
                load_cell_ids()
                state.start_measurement()
                input_provider = StreamlitInputProvider(state)
                worker = StreamlitWorker(
                    state.config,
                    input_provider,
                    state.event_queue,
                    device=device
                )
                worker.start()
                state.worker = worker
                st.rerun()
    with col_btn2:
        if state.is_paused:
            if st.button("Resume", disabled=not state.is_running):
                if state.worker:
                    state.worker.resume()
                    state.resume_measurement()
                    st.rerun()
        else:
            if st.button("Pause", disabled=not state.is_running):
                if state.worker:
                    state.worker.pause()
                    state.pause_measurement()
                    st.rerun()
    
    col_btn3, col_btn4, _ = st.columns([2, 2, 3])
    with col_btn3:
        if st.button("Undo", disabled=not state.is_running):
            if state.worker:
                state.worker.undo()
                state.undo_last_cell()
                st.rerun()
    with col_btn4:
        if st.button("Stop", disabled=not state.is_running):
            if state.worker:
                state.worker.stop()
                state.stop_measurement()
                st.rerun()

    if state.is_running and state.use_mock and state.mock_device is not None:
        st.divider()
        if state.is_probing:
            if st.button("⬆ Lift Probe", use_container_width=True):
                state.mock_device.set_probing(False)
                state.is_probing = False
                st.rerun()
        else:
            col_probe_normal, col_probe_outlier, col_probe_acir_outlier = st.columns(3)
            with col_probe_normal:
                if st.button("⬇ Probe", use_container_width=True, type="primary"):
                    state.mock_device.set_probing(True)
                    state.is_probing = True
                    st.rerun()
            with col_probe_outlier:
                if st.button("⬇ Probe (OCV Outlier)", use_container_width=True):
                    state.mock_device.set_probing(True, ocv_outlier=True)
                    state.is_probing = True
                    st.rerun()
            with col_probe_acir_outlier:
                if st.button("⬇ Probe (ACIR Outlier)", use_container_width=True):
                    state.mock_device.set_probing(True, acir_outlier=True)
                    state.is_probing = True
                    st.rerun()
    col_status1, col_status2, col_status3 = st.columns(3)
    with col_status1:
        st.markdown('<div style="font-size:18px;font-weight:bold;">Status</div>', unsafe_allow_html=True)
        st.markdown(f'<div style="font-size:18px;">{state.status}</div>', unsafe_allow_html=True)
    with col_status2:
        st.markdown('<div style="font-size:18px;font-weight:bold;">OCV (V)</div>', unsafe_allow_html=True)
        if state.live_ocv is not None:
            st.markdown(f'<div style="font-size:18px;">{state.live_ocv:.4f}</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div style="font-size:18px;">--</div>', unsafe_allow_html=True)
    with col_status3:
        st.markdown('<div style="font-size:18px;font-weight:bold;">ACIR (mΩ)</div>', unsafe_allow_html=True)
        if state.live_acir is not None:
            st.markdown(f'<div style="font-size:18px;">{state.live_acir:.2f}</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div style="font-size:18px;">--</div>', unsafe_allow_html=True)

with right_col:
    st.markdown('<div style="font-size:24px;font-weight:bold;">Measurements</div>', unsafe_allow_html=True)
    if state.history_data:
        import pandas as pd
        df = pd.DataFrame(state.history_data)

        rows = ["\t".join(df.columns)]
        rows += ["\t".join(str(v) for v in row) for row in df.itertuples(index=False)]
        tsv = "\\n".join(rows)
        st_components.html(f"""
            <button onclick="navigator.clipboard.writeText('{tsv}').then(() => {{
                this.innerText = '✓ Copied!';
                setTimeout(() => this.innerText = 'Copy table', 1500);
            }})" style="padding:4px 12px;cursor:pointer;font-size:14px;">Copy table</button>
        """, height=40)

        df.index = pd.RangeIndex(start=1, stop=len(df) + 1)
        st.dataframe(df, width='stretch', height=900)
    else:
        st.info("No measurements yet. Click Start to begin.")


if state.worker and state.worker.is_alive() and state.is_running:
    import time
    time.sleep(0.3)
    st.rerun()

if state.bricks_loading:
    import time
    time.sleep(0.2)
    st.rerun()

if state.worker and not state.worker.is_alive():
    state.worker = None
