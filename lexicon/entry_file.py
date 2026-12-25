"""The name of an entry's file.

A headword is its own file name, with one exception: a file name cannot hold a slash, so "N/A" is written to
N%2FA.json and "c/o" to c%2Fo.json. The entry inside says the headword as it is written, and that is the one the
dictionary shows and finds; the file's name is only where the entry is kept. No script that makes an entry from a
written one imports this, so a change here derives nothing again (ingest_v4.code_mark)."""


def stem(headword):
    """The file name, without .json, of the entry for a headword."""
    return headword.replace("%", "%25").replace("/", "%2F")


def headword(stem):
    """The headword an entry file's name stands for."""
    return stem.replace("%2F", "/").replace("%25", "%")
