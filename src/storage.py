"""Saving and loading the result tables (Parquet files) that the dashboard reads.

The heavy work happens once in the pipeline. The dashboard only READS these files, so it
opens instantly. Every function takes the folder to use, so the demo results and each
upload live in their own folders and never overwrite each other.

Call graph:
    save_table(table, name, folder)
    load_table(name, folder)
    table_exists(name, folder)
    delete_table(name, folder)
"""
import pandas as pd
from . import config


def choose_folder(folder):
    """Picks the folder to use.
    In: a folder, or None. Out: that folder, or the demo results folder when None."""
    if folder is None:
        return config.RESULTS_FOLDER
    return folder


def save_table(table, name, folder=None):
    """Saves a table as <folder>/<name>.parquet.
    In: the table, its name and the folder (None = demo results). Out: nothing."""
    folder = choose_folder(folder)
    folder.mkdir(parents=True, exist_ok=True)
    table.to_parquet(folder / f"{name}.parquet")


def load_table(name, folder=None):
    """Reads <folder>/<name>.parquet back into a table.
    In: the table name and the folder (None = demo results). Out: the table."""
    folder = choose_folder(folder)
    return pd.read_parquet(folder / f"{name}.parquet")


def table_exists(name, folder=None):
    """Says whether a saved table is there.
    In: the table name and the folder (None = demo results). Out: True or False."""
    folder = choose_folder(folder)
    file_path = folder / f"{name}.parquet"
    return file_path.exists()


def delete_table(name, folder=None):
    """Removes a saved table if it is there (used so a re-run never shows an old table).
    In: the table name and the folder (None = demo results). Out: nothing."""
    folder = choose_folder(folder)
    file_path = folder / f"{name}.parquet"
    if file_path.exists():
        file_path.unlink()
