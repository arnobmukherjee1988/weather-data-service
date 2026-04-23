"""
main.py
-------
Entry point for the Weather Data Service.
Reads config.yaml and runs the full ingestion pipeline.

Usage:
    python main.py
    python main.py config/custom_config.yaml
    python main.py --log-level DEBUG
"""

import argparse
import logging
import sys
from pathlib import Path

import yaml

from src.ingestion import run_ingestion


# ---------------------------------------------------------------------------
# Logging setup
# ---------------------------------------------------------------------------

def configure_logging(level: str = "INFO") -> None:
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler("weather_service.log"),
        ],
    )


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_config(path: Path) -> dict:
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    with path.open("r") as f:
        cfg = yaml.safe_load(f)
    if not isinstance(cfg, dict):
        raise ValueError("Config file did not load as a dictionary.")
    return cfg


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description="Weather Data Service")
    parser.add_argument(
        "config",
        nargs="?",
        default="config/config.yaml",
        help="Path to config YAML file (default: config/config.yaml)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="Logging level: DEBUG, INFO, WARNING, ERROR (default: INFO)",
    )
    args = parser.parse_args()

    configure_logging(args.log_level)
    logger = logging.getLogger("main")

    config_path = Path(args.config)

    try:
        logger.info("Loading config: %s", config_path)
        cfg = load_config(config_path)
        logger.info("Starting ingestion pipeline")
        run_ingestion(cfg)
        logger.info("Pipeline completed successfully")
    except Exception as exc:
        logger.exception("Fatal error: %s", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
