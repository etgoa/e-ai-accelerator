"""Private archive publication. No operation removes or rewrites the handoff."""

import ctypes
import os
import re
import stat
import tempfile
import time
from pathlib import Path

from .handoff import digest
from .store import Conflict


def _windows(path: Path, create: bool) -> None:
    """Create protected NTFS directories and validate owner and inherited ACEs."""
    from ctypes import byref, c_void_p, c_wchar_p, c_ulong

    adv = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    volume = ctypes.create_unicode_buffer(64)
    if (kernel.GetDriveTypeW(path.anchor) != 3 or not kernel.GetVolumeInformationW(
            path.anchor, None, 0, None, None, None, volume, 64) or volume.value != "NTFS"):
        raise Conflict("unsupported_volume")

    def require(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    token = c_void_p()
    require(adv.OpenProcessToken(c_void_p(-1), 8, byref(token)))
    try:
        data = ctypes.create_string_buffer(1024)
        size = c_ulong()
        require(adv.GetTokenInformation(token, 1, data, len(data), byref(size)))
        user = c_wchar_p()
        require(adv.ConvertSidToStringSidW(c_void_p.from_buffer(data), byref(user)))
        sid = user.value
        kernel.LocalFree(user)
    finally:
        kernel.CloseHandle(token)

    descriptor = c_void_p()
    if create:
        class Attributes(ctypes.Structure):
            _fields_ = [("length", c_ulong), ("security", c_void_p), ("inherit", ctypes.c_int)]

        acl = f"D:P(A;OICI;FA;;;{sid})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
        require(adv.ConvertStringSecurityDescriptorToSecurityDescriptorW(acl, 1, byref(descriptor), None))
        try:
            attrs = Attributes(ctypes.sizeof(Attributes), descriptor, 0)
            require(kernel.CreateDirectoryW(str(path), byref(attrs)))
        finally:
            kernel.LocalFree(descriptor)

    error = adv.GetNamedSecurityInfoW(str(path), 1, 5, None, None, None, None, byref(descriptor))
    if error:
        raise ctypes.WinError(error)
    try:
        text = c_wchar_p()
        require(adv.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            descriptor, 1, 5, byref(text), None))
        sddl = text.value
        kernel.LocalFree(text)
    finally:
        kernel.LocalFree(descriptor)
    owner, _, acl = sddl.partition("D:")
    allowed = {sid, "BA", "SY"}
    if path.is_dir() and not acl.startswith("P"):
        raise Conflict("unprotected_directory")
    if owner != "O:" + sid or not re.fullmatch(r"[PAI]*(\(A;[^()]*\))+", acl):
        raise Conflict("unsafe_owner_or_dacl")
    for ace in re.findall(r"\(([^()]*)\)", acl):
        fields = ace.split(";")
        if len(fields) != 6 or fields[-1] not in allowed:
            raise Conflict("unsafe_dacl")


def private(path: Path, *, create=False) -> None:
    if os.name == "nt":
        _windows(path, create)
    else:
        if create:
            path.mkdir(mode=0o700)
        info = path.lstat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise Conflict("unsafe_permissions")
    if path.is_symlink() or path.resolve() != path or getattr(path, "is_junction", lambda: False)():
        raise Conflict("redirected_archive")


def outside(path: Path) -> None:
    """Reject linked path components and both ordinary and bare checkouts."""
    if str(path).startswith(("//", "\\\\")):
        raise Conflict("network_path")
    for directory in (path, *path.parents):
        if (directory.is_symlink() or getattr(directory, "is_junction", lambda: False)()
                or directory.resolve() != directory or os.path.lexists(directory / ".git")
                or ((directory / "HEAD").exists() and (directory / "objects").exists())):
            raise Conflict("unsafe_archive_location")


def location(home: Path, repo: str, key: str, run_id: str, *, create=False) -> Path:
    folder = home / ".e-ai-accelerator"
    outside(folder)
    if create:
        for parent in (home, folder):
            if not os.path.lexists(parent):
                private(parent, create=True)
    for name in ("archives", repo, key, run_id):
        if name != "archives" and not re.fullmatch(r"[0-9a-f-]{1,64}", name):
            raise Conflict("unsafe_archive_id")
        folder /= name
        outside(folder)
        if os.path.lexists(folder):
            if not folder.is_dir():
                raise Conflict("unsafe_archive_location")
            private(folder)
        elif create:
            private(folder, create=True)
    return folder


def read_single(path: Path) -> bytes:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or path.resolve() != path:
        raise Conflict("unsafe_file")
    with path.open("rb") as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise Conflict("file_changed")
        data = stream.read()
    if not os.path.samestat(info, path.lstat()):
        raise Conflict("file_changed")
    return data


def verify(path: Path, data: bytes) -> None:
    private(path)
    saved = read_single(path)
    if len(saved) != len(data) or digest(saved) != digest(data):
        raise Conflict("archive_mismatch")


def publish(folder: Path, data: bytes) -> Path:
    """Publish once, preserving conflicting files and failed temporaries for recovery."""
    final = folder / (digest(data) + ".md")
    outside(folder)
    private(folder)
    if os.path.lexists(final):
        verify(final, data)
        return final
    fd, name = tempfile.mkstemp(dir=folder, prefix=".pending-")
    tmp = Path(name)
    with os.fdopen(fd, "wb") as stream:
        private(tmp)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    verify(tmp, data)
    for wait in (0, 0.1, 0.3):
        if wait:
            time.sleep(wait)
        outside(folder)
        private(folder)
        verify(tmp, data)
        if os.path.lexists(final):
            break
        if os.name == "nt":
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            if not kernel.MoveFileExW(str(tmp), str(final), 8):
                code = ctypes.get_last_error()
                if code in (5, 32) and wait != 0.3:
                    continue
                raise ctypes.WinError(code)
        else:
            os.link(tmp, final)
            tmp.unlink()
            handle = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(handle)
            finally:
                os.close(handle)
        break
    verify(final, data)
    return final
