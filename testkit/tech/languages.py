"""Languages: the interface is English and offers nothing else; Arabic and French in chats, files and previews run the
right way; amounts and dates of other countries are read as written (the files area reads them, too)."""
from . import reach


def run(app_dir, work, **k) -> dict:
    return reach.run(app_dir, work, parts="language", more=("test_language_choice_0052", "test_arabic_files", "test_arabic_approval_0052"), **k)
