"""The whole suite three times in a row: it belongs to the frozen commit and to a machine that does nothing else."""


def run(app_dir, work, seed=1, amount=3, only="", say=print) -> dict:
    return {"state": "NOT RUN", "said": "three runs of the whole suite are made on the frozen commit, by the one who runs the suite"}
