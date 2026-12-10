# Author: Giovanni Squillero <giovanni.squillero@polito.it>
# Copyright © 2026 Giovanni Squillero / Politecnico di Torino
# https://github.com/squillero/computational-intelligence
# Free under certain conditions; see LICENSE for details.

"""The signature of a submission: a hash of its code, as a team shares it."""

import ast
import hashlib
from pathlib import Path

__all__ = [
    "PLAYER_FILE",
    "SIGNED_SUFFIXES",
    "differences",
    "fingerprint",
    "signature",
    "tag",
]

PLAYER_FILE = "player.py"
# The files that are part of the code: Python, and what looks like data it
# may read; the others, such as README.md or notes.txt, don't count
SIGNED_SUFFIXES = frozenset(
    {
        # The code
        ".py",
        # Data, as text
        ".json",
        ".jsonl",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".csv",
        ".tsv",
        ".xml",
        ".sql",
        # Data, binary
        ".dat",
        ".bin",
        ".npy",
        ".npz",
        ".pkl",
        ".pickle",
        ".joblib",
        ".h5",
        ".hdf5",
        ".parquet",
        ".feather",
        ".arrow",
        ".msgpack",
        ".db",
        ".sqlite",
        ".sqlite3",
        ".pt",
        ".pth",
        ".ckpt",
        ".safetensors",
        ".onnx",
        ".keras",
        # Data, compressed
        ".gz",
        ".bz2",
        ".xz",
        ".lzma",
        ".zip",
    }
)
# The class attributes that differ between the submissions of a team
PERSONAL_ATTRIBUTES = frozenset({"AUTHOR", "POLITO_ID"})


def fingerprint(directory: Path) -> dict[str, str]:
    """Returns a digest of each file of the code of a submission, by its path.

    Only the files with an extension in `SIGNED_SUFFIXES`, in any case, are
    part of the code; hidden files and `__pycache__` are left out. The digests ignore what may differ between the submissions of a team:
    the `AUTHOR` and `POLITO_ID` of `player.py`, and the layout that editors
    change on their own. A Python file is compared by its syntax tree, which
    leaves out blanks, indentation, line breaks, quotes, and comments; any
    other text file, without its blanks.
    """

    digests = dict()
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(directory)
        hidden = any(p.startswith(".") or p == "__pycache__" for p in relative.parts)
        is_code = path.suffix.lower() in SIGNED_SUFFIXES
        if path.is_file() and is_code and not hidden:
            content = _normalized(path, is_player=relative.as_posix() == PLAYER_FILE)
            digests[relative.as_posix()] = hashlib.blake2b(
                content, digest_size=16
            ).hexdigest()
    return digests


def signature(digests: dict[str, str]) -> str:
    """Returns the 512-bit BLAKE2b of a submission, from its `fingerprint`."""
    code = hashlib.blake2b()
    for path, digest in sorted(digests.items()):
        code.update(f"{path}\0{digest}\n".encode())
    return code.hexdigest()


def tag(code: str) -> str:
    """Returns the 32-bit BLAKE2b of a `signature`, as `0x0123ABCD`."""
    digest = hashlib.blake2b(bytes.fromhex(code), digest_size=4)
    return f"0x{digest.hexdigest().upper()}"


def _normalized(path: Path, is_player: bool) -> bytes:
    """Returns the content of a file, without what editors may change."""
    data = path.read_bytes()
    if path.suffix == ".py":
        try:
            tree = ast.parse(data)
        except SyntaxError, ValueError:
            pass  # compared as text, below
        else:
            if is_player:
                _drop_personal_attributes(tree)
            return ast.dump(tree).encode()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    return "".join(text.split()).encode()


def _drop_personal_attributes(tree: ast.Module) -> None:
    """Removes the assignments of `AUTHOR` and `POLITO_ID` in the classes."""

    def is_personal(statement: ast.stmt) -> bool:
        match statement:
            case ast.Assign(targets=targets):
                return all(
                    isinstance(t, ast.Name) and t.id in PERSONAL_ATTRIBUTES
                    for t in targets
                )
            case ast.AnnAssign(target=ast.Name(id=name)):
                return name in PERSONAL_ATTRIBUTES
        return False

    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    for node in classes:
        node.body = [s for s in node.body if not is_personal(s)]


def differences(fingerprints: dict[str, dict[str, str]]) -> list[str]:
    """Returns the files that differ between some submissions, or are missing."""
    return sorted(
        path
        for path in set().union(*fingerprints.values())
        if len({digests.get(path) for digests in fingerprints.values()}) > 1
    )
