"""A fresh Windows AppContainer and kill-on-close job for one local command."""

import codecs
import ctypes as ct
import msvcrt
import os
import subprocess
import time
from contextlib import ExitStack, contextmanager
from ctypes import wintypes as wt
from pathlib import Path
from uuid import uuid4

import win32api
import win32con
import win32job
import win32security

kernel = ct.WinDLL("kernel32", use_last_error=True)
userenv = ct.WinDLL("userenv", use_last_error=True)
advapi = ct.WinDLL("advapi32", use_last_error=True)
SECURITY_CAPABILITIES = 0x20009
HANDLE_LIST = 0x20002
JOB_LIST = 0x2000D
STARTF_USESTDHANDLES = 0x100
EXTENDED_STARTUPINFO_PRESENT = 0x80000


class _Startup(ct.Structure):
    _fields_ = [
        ("cb", wt.DWORD),
        ("reserved", wt.LPWSTR), ("desktop", wt.LPWSTR), ("title", wt.LPWSTR),
        ("x", wt.DWORD), ("y", wt.DWORD), ("width", wt.DWORD), ("height", wt.DWORD),
        ("columns", wt.DWORD), ("rows", wt.DWORD), ("fill", wt.DWORD), ("flags", wt.DWORD),
        ("show", wt.WORD), ("reserved_size", wt.WORD), ("reserved2", ct.c_void_p),
        ("stdin", wt.HANDLE), ("stdout", wt.HANDLE), ("stderr", wt.HANDLE),
        ("attributes", ct.c_void_p),
    ]


class _Process(ct.Structure):
    _fields_ = [("process", wt.HANDLE), ("thread", wt.HANDLE), ("pid", wt.DWORD),
                ("tid", wt.DWORD)]


class _Sid(ct.Structure):
    _fields_ = [("sid", ct.c_void_p), ("attributes", wt.DWORD)]


class _Capabilities(ct.Structure):
    _fields_ = [("container", ct.c_void_p), ("sids", ct.POINTER(_Sid)),
                ("count", wt.DWORD), ("reserved", wt.DWORD)]


def _check(success):
    if not success:
        raise ct.WinError(ct.get_last_error())


@contextmanager
def profile():
    name = "Leornian.Command." + uuid4().hex
    sid = ct.c_void_p()
    result = userenv.CreateAppContainerProfile(name, name, name, None, 0, ct.byref(sid))
    if result:
        raise ct.WinError(result & 0xFFFF)
    try:
        yield sid
    finally:
        advapi.FreeSid(sid)
        result = userenv.DeleteAppContainerProfile(name)
        if result:
            raise ct.WinError(result & 0xFFFF)


def grant_scratch(path: Path, sid, *, write: bool):
    """Only adjust ACLs on new temporary directories owned by this command."""
    text = wt.LPWSTR()
    _check(advapi.ConvertSidToStringSidW(sid, ct.byref(text)))
    try:
        package = win32security.ConvertStringSidToSid(text.value)
    finally:
        kernel.LocalFree(text)
    acl = win32security.ACL()
    current = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    owner = win32security.GetTokenInformation(current, win32security.TokenUser)[0]
    flags = win32con.CONTAINER_INHERIT_ACE | win32con.OBJECT_INHERIT_ACE
    acl.AddAccessAllowedAceEx(win32security.ACL_REVISION_DS, flags, win32con.GENERIC_ALL, owner)
    mask = 0x1301BF if write else 0x1200A9  # Modify / read and execute
    acl.AddAccessAllowedAceEx(win32security.ACL_REVISION_DS, flags, mask, package)
    win32security.SetNamedSecurityInfo(
        str(path), win32security.SE_FILE_OBJECT,
        win32security.DACL_SECURITY_INFORMATION | win32security.PROTECTED_DACL_SECURITY_INFORMATION,
        None, None, acl, None,
    )


def _job(stack):
    job = win32job.CreateJobObject(None, "Leornian.Command." + uuid4().hex)
    stack.callback(job.Close)
    info = win32job.QueryInformationJobObject(job, win32job.JobObjectExtendedLimitInformation)
    basic = info["BasicLimitInformation"]
    basic["LimitFlags"] = (win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE |
                           win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS |
                           win32job.JOB_OBJECT_LIMIT_JOB_MEMORY)
    basic["ActiveProcessLimit"] = 64
    info["JobMemoryLimit"] = 2 * 1024**3
    win32job.SetInformationJobObject(job, win32job.JobObjectExtendedLimitInformation, info)
    return job


def _start(stack, job, sid, network, cwd, argv, env, handles):
    internet = ct.c_void_p()
    capabilities = _Capabilities(container=sid)
    if network:
        _check(advapi.ConvertStringSidToSidW("S-1-15-3-1", ct.byref(internet)))
        stack.callback(kernel.LocalFree, internet)
        capabilities.sids = ct.pointer(_Sid(internet, win32con.SE_GROUP_ENABLED))
        capabilities.count = 1

    attributes = {
        SECURITY_CAPABILITIES: capabilities,
        HANDLE_LIST: (wt.HANDLE * 3)(*handles),
        JOB_LIST: wt.HANDLE(int(job)),
    }
    size = ct.c_size_t()
    kernel.InitializeProcThreadAttributeList(None, len(attributes), 0, ct.byref(size))
    buffer = ct.create_string_buffer(size.value)
    _check(kernel.InitializeProcThreadAttributeList(buffer, len(attributes), 0, ct.byref(size)))
    stack.callback(kernel.DeleteProcThreadAttributeList, buffer)
    for key, value in attributes.items():
        _check(kernel.UpdateProcThreadAttribute(
            buffer, 0, key, ct.byref(value), ct.c_size_t(ct.sizeof(value)), None, None,
        ))
    startup = _Startup(cb=ct.sizeof(_Startup), flags=STARTF_USESTDHANDLES,
                       stdin=handles[0], stdout=handles[1], stderr=handles[2],
                       attributes=ct.addressof(buffer))
    process = _Process()
    flags = (subprocess.CREATE_NO_WINDOW | win32con.CREATE_UNICODE_ENVIRONMENT |
             EXTENDED_STARTUPINFO_PRESENT)
    environment = "\0".join(f"{k}={v}" for k, v in sorted(env.items())) + "\0\0"
    command = ct.create_unicode_buffer(subprocess.list2cmdline(argv))
    _check(kernel.CreateProcessW(
        argv[0], command, None, None, True, flags, ct.c_wchar_p(environment),
        str(cwd), ct.byref(startup), ct.byref(process),
    ))
    kernel.CloseHandle(wt.HANDLE(process.thread))
    handle = wt.HANDLE(process.process)
    stack.callback(kernel.CloseHandle, handle)
    return handle


def _drain(fd, decoder, channel, emit):
    n = wt.DWORD()
    handle = wt.HANDLE(msvcrt.get_osfhandle(fd))
    if not kernel.PeekNamedPipe(handle, None, 0, None, ct.byref(n), None):
        if ct.get_last_error() == 109:  # All writers closed.
            return False
        raise ct.WinError(ct.get_last_error())
    if n.value:
        emit(channel, decoder.decode(os.read(fd, min(n.value, 65536))))
    return bool(n.value)


def execute(sid, network, cwd, argv, env, timeout, emit, cancelled):
    with ExitStack() as stack:
        job = _job(stack)
        readers = []
        with ExitStack() as child:
            stdin = os.open(os.devnull, os.O_RDONLY)
            child.callback(os.close, stdin)
            handles = [msvcrt.get_osfhandle(stdin)]
            for channel in ("stdout", "stderr"):
                reader, writer = os.pipe()
                stack.callback(os.close, reader)
                child.callback(os.close, writer)
                handles.append(msvcrt.get_osfhandle(writer))
                readers.append((reader, codecs.getincrementaldecoder("utf-8")("replace"), channel))
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            process = _start(stack, job, sid, network, cwd, argv, env, handles)
        deadline = time.monotonic() + timeout
        code = wt.DWORD()
        outcome = "cancelled"
        next_check = 0.0
        try:
            while True:
                # The callback checks durable permissions. Keep its database reads
                # independent from the higher frequency required for pipe draining.
                if time.monotonic() >= next_check:
                    if cancelled():
                        break
                    next_check = time.monotonic() + 0.25
                for stream in readers:
                    _drain(*stream, emit)
                if kernel.WaitForSingleObject(process, 15) == 0:
                    _check(kernel.GetExitCodeProcess(process, ct.byref(code)))
                    outcome = "completed" if code.value == 0 else "failed"
                    break
                if time.monotonic() >= deadline:
                    outcome = "timed_out"
                    break
        finally:
            win32job.TerminateJobObject(job, 1)
            deadline = time.monotonic() + 5
            while win32job.QueryInformationJobObject(
                job, win32job.JobObjectBasicAccountingInformation,
            )["ActiveProcesses"]:
                if time.monotonic() >= deadline:
                    raise TimeoutError("The command process tree has not exited.")
                time.sleep(0.01)
        for fd, decoder, channel in readers:
            while _drain(fd, decoder, channel, emit):
                pass
            tail = decoder.decode(b"", final=True)
            if tail:
                emit(channel, tail)
        return {"outcome": outcome,
                "exit_code": code.value if outcome in {"completed", "failed"} else None}
