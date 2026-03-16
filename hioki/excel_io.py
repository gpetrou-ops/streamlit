from dataclasses import dataclass
import logging
import openpyxl
from openpyxl.styles import Font
import shutil
import json
import os
import datetime
import numpy as np
from .core import SessionResult, Config


@dataclass
class TemplateData:
    brick_names: list[str]
    cell_ids_by_brick: dict[str, list[str]]


def read_template_metadata(template_file: str, lookup_sheet: str) -> TemplateData:
    wb = openpyxl.load_workbook(template_file, read_only=True)
    try:
        ws = wb[lookup_sheet]

        brick_names: list[str] = []
        cell_ids_by_brick: dict[str, list[str]] = {}

        for col in range(1, 100):
            name = ws.cell(row=1, column=col).value
            if name is None:
                break
            brick_names.append(str(name))

            cell_ids: list[str] = []
            for row in range(2, 202):
                val = ws.cell(row=row, column=col).value
                if val is None:
                    break
                cell_ids.append(str(val))
            cell_ids_by_brick[str(name)] = cell_ids

        return TemplateData(brick_names=brick_names, cell_ids_by_brick=cell_ids_by_brick)
    finally:
        wb.close()


def write_results_file(
    template_file: str,
    results_file: str,
    session: SessionResult,
    config: Config,
    template_type: str,
    brick_name: str,
    cell_ids: list[str],
) -> list[str]:
    temp_file = results_file[:-5] + '.tmp.xlsx'
    shutil.copy(template_file, temp_file)
    wb = openpyxl.load_workbook(temp_file)
    try:
        ws = wb[template_type]

        ws['C3'] = datetime.datetime.now().strftime('%d/%m/%Y')
        ws['D3'] = session.sn
        ws['E3'] = brick_name

        for i, cell_id in enumerate(cell_ids):
            ws[f'{config.col_cell_id}{config.row_start + i}'] = cell_id

        ocv_values: list[tuple[int, float]] = []
        acir_values: list[tuple[int, float]] = []

        for result in session.results:
            row = result.row
            if row is None:
                continue

            if isinstance(result.ocv, (int, float)):
                ocv_val = round(abs(result.ocv), 4)
                ocv_values.append((row, ocv_val))
            else:
                ocv_val = result.ocv

            if isinstance(result.acir, (int, float)):
                acir_val = round(abs(result.acir), 2)
                acir_values.append((row, acir_val))
            else:
                acir_val = result.acir

            ws[f'{config.col_ocv}{row}'] = ocv_val
            ws[f'{config.col_acir}{row}'] = acir_val

        row_to_cell_id = {}
        for result in session.results:
            if result.row is not None:
                row_to_cell_id[result.row] = result.cell_id

        outlier_cell_ids: list[str] = []

        if len(ocv_values) > 0:
            ocv_array = np.array([ocv for _, ocv in ocv_values])
            lower = np.median(ocv_array) - config.ocv_outlier_threshold

            existing_font = ws[f'{config.col_ocv}{config.row_start}'].font
            font_size = existing_font.size if existing_font.size else 16
            red_font = Font(color="FF0000", size=font_size)

            for row, ocv in ocv_values:
                if ocv < lower:
                    ws[f'{config.col_ocv}{row}'].font = red_font
                    cell_id = row_to_cell_id.get(row)
                    if cell_id:
                        outlier_cell_ids.append(cell_id)

        if len(acir_values) > 0:
            acir_array = np.array([acir for _, acir in acir_values])
            try:
                p5 = np.percentile(acir_array, 5)
                p95 = np.percentile(acir_array, 95)
                middle_mask = (acir_array >= p5) & (acir_array <= p95)
                middle = acir_array[middle_mask]
                mean_middle = middle.mean() if middle.size > 0 else acir_array.mean()
            except Exception:
                mean_middle = acir_array.mean()

            acir_threshold = mean_middle * config.acir_outlier_multiplier

            existing_font = ws[f'{config.col_acir}{config.row_start}'].font
            font_size = existing_font.size if existing_font.size else 16
            red_font = Font(color="FF0000", size=font_size)

            high_acir = [(row, acir) for row, acir in acir_values if acir > acir_threshold]
            high_acir.sort(key=lambda t: t[1], reverse=True)
            top_acir = high_acir[:3]
            for row, acir in top_acir:
                cell_id = row_to_cell_id.get(row)
                if cell_id:
                    outlier_cell_ids.append(cell_id)
                try:
                    ws[f'{config.col_acir}{row}'].font = red_font
                except Exception as e:
                    logging.warning(f"Failed to highlight ACIR outlier row {row}: {e}")

        wb.save(temp_file)
        os.replace(temp_file, results_file)
        return list(dict.fromkeys(outlier_cell_ids))
    except Exception:
        try:
            os.remove(temp_file)
        except Exception:
            pass
        raise
    finally:
        wb.close()


def save_checkpoint(session: SessionResult) -> None:
    path = os.path.splitext(session.results_file)[0] + "_checkpoint.json"
    tmp = path + ".tmp"
    data = {
        "sn": session.sn,
        "brick": session.brick,
        "results_file": session.results_file,
        "results": [
            {
                "cell_id": r.cell_id,
                "ocv": r.ocv,
                "acir": r.acir,
                "status": r.status,
                "row": r.row,
            }
            for r in session.results
        ],
    }
    with open(tmp, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


def remove_checkpoint(session: SessionResult) -> None:
    path = os.path.splitext(session.results_file)[0] + "_checkpoint.json"
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
