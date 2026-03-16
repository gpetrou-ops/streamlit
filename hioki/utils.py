import logging
import logging.config
import os
import yaml


def setup_logging(config_path: str = 'logging.yaml'):
    if os.path.exists(config_path):
        with open(config_path) as f:
            cfg = yaml.safe_load(f)
        logging.config.dictConfig(cfg)
    else:
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s.%(msecs)03d %(levelname)s %(message)s',
            datefmt='%H:%M:%S'
        )
