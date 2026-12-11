import os
import shutil
import powermake
import powermake.architecture
import typing as T

def windows_refresh_path_from_registry() -> None:
    """Rebuild PATH from the registry (System + User), like a fresh shell would."""

    import winreg

    def read_env(root, subkey):
        try:
            with winreg.OpenKey(root, subkey) as key:
                value, _ = winreg.QueryValueEx(key, "Path")
                return value
        except FileNotFoundError:
            return ""

    system_path = read_env(
        winreg.HKEY_LOCAL_MACHINE,
        r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
    )
    user_path = read_env(winreg.HKEY_CURRENT_USER, r"Environment")

    os.environ["PATH"] = os.environ["PATH"] + ';' + system_path + ';' + user_path

def windows_get_perl(config: powermake.Config) -> str:
    if config.target_is_windows():
        PERL_DEFAULT_INSTALL_PATH = "C:\\Strawberry\\perl\\bin\\perl.exe"
    else:
        PERL_DEFAULT_INSTALL_PATH = "C:\\msys64\\usr\\bin\\perl.exe"
        os.environ["PATH"] = f"C:\\msys64\\usr\\bin{os.pathsep}{os.environ['PATH']}"

    if os.path.exists(PERL_DEFAULT_INSTALL_PATH):
        return PERL_DEFAULT_INSTALL_PATH

    if config.target_is_windows():
        if powermake.run_command(config, ["winget", "install", "--disable-interactivity", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements", "-e", "--id", "StrawberryPerl.StrawberryPerl"]) != 0:
            raise powermake.PowerMakeRuntimeError("Unable to install Strawberry Perl, required to compile OpenSSL")
        windows_refresh_path_from_registry()
    else:
        if not os.path.exists("C:\\msys64\\usr\\bin\\bash.exe"):
            if powermake.run_command(config, ["winget", "install", "--disable-interactivity", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements", "-e", "--id", "MSYS2.MSYS2"]) != 0:
                raise powermake.PowerMakeRuntimeError("Unable to install msys2 Perl, required to compile OpenSSL for Android")
        if powermake.run_command(config, ["pacman", "-S", "--needed", "--noconfirm", "make", "perl"]) != 0:
            raise powermake.PowerMakeRuntimeError("Unable to install msys2 Perl, required to compile OpenSSL for Android")

    if os.path.exists(PERL_DEFAULT_INSTALL_PATH):
        return PERL_DEFAULT_INSTALL_PATH

    perl_exe = shutil.which("perl")

    if perl_exe is None:
        raise powermake.PowerMakeRuntimeError("Unable to find Perl, required to compile OpenSSL")

    return perl_exe

def windows_get_nasm(config: powermake.Config) -> None:
    if shutil.which("nasm") is not None:
        return

    if powermake.run_command(config, ["winget", "install", "--disable-interactivity", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements", "-e", "--id", "NASM.NASM"]) != 0:
        raise powermake.PowerMakeRuntimeError("Unable to install Nasm, required to compile OpenSSL")
    windows_refresh_path_from_registry()

    if shutil.which("nasm") is None:
        raise powermake.PowerMakeRuntimeError("Unable to find Strawberry Perl, required to compile OpenSSL")

def on_build(config: powermake.Config) -> None:
    if config._args_parsed.install is not None:
        install_path = config._args_parsed.install
    else:
        install_path = "./install"
    
    openssl_dir = os.path.join(install_path, "ssl")

    if config.host_is_windows() and not config.target_is_windows():
        install_path = install_path.replace('\\', '/')
        openssl_dir = openssl_dir.replace('\\', '/')

    configure_args = [f"--prefix={install_path}", f"--openssldir={openssl_dir}", "no-fuzz-afl", "no-fuzz-libfuzzer", "no-tests"]

    if config.host_is_windows():
        perl_exe = windows_get_perl(config)
    else:
        perl_exe = shutil.which("perl")

    if perl_exe is None:
        raise powermake.PowerMakeRuntimeError("Unable to find perl, required to compile OpenSSL")

    if config.host_is_windows():
        windows_get_nasm(config)
        os.environ["AS"] = shutil.which("nasm") or ""
        os.environ["ASM"] = shutil.which("nasm") or ""

    target = None
    if config.target_is_android():
        if config.target_simplified_architecture == "x86":
            target = "linux-x86" if config.host_is_windows() else "android-x86"
        elif config.target_simplified_architecture == "x64":
            target = "linux-x86_64" if config.host_is_windows() else "android-x86_64"
        elif config.target_simplified_architecture == "arm64":
            target = "linux-aarch64" if config.host_is_windows() else "android-arm64"
        elif config.target_simplified_architecture == "arm32":
            target = "linux-armv4" if config.host_is_windows() else "android-arm"
        else:
            target = "linux-aarch64" if config.host_is_windows() else "android"
        os.environ["ANDROID_NDK_ROOT"] = os.path.join(config.sdk_path, "ndk", "27.3.13750724")
        if config.c_compiler is not None:
            ranlib = shutil.which(os.path.join(os.path.dirname(config.c_compiler.path), "llvm-ranlib"))
            if ranlib is not None:
                os.environ["RANLIB"] = ranlib
            os.environ["PATH"] = f"{os.path.join(config.sdk_path, 'jdk', 'jdk-21.0.2', 'bin')}{os.pathsep}{os.path.dirname(config.c_compiler.path)}{os.pathsep}{os.environ['PATH']}"
        if config.host_is_windows():
            if shutil.which("make") is None:
                if powermake.run_command(config, ["winget", "install", "--disable-interactivity", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements", "-e", "--id", "GnuWin32.Make"]) != 0:
                    raise powermake.PowerMakeRuntimeError("Unable to install GNU Make, required to compile OpenSSL for Android")
                os.environ["PATH"] = f"C:\\Program Files (x86)\\GnuWin32\\bin{os.pathsep}{os.environ['PATH']}"
            os.environ["ANDROID_NDK_ROOT"] = os.environ["ANDROID_NDK_ROOT"].replace("\\", "/")
            os.environ["RANLIB"] = os.environ["RANLIB"].replace("\\", "/")
    elif config.target_is_mingw() and config.target_simplified_architecture == "x86":
        target = "mingw"
    elif config.target_is_mingw() and config.target_simplified_architecture == "x64":
        target = "mingw64"
    elif config.target_is_linux() and config.target_simplified_architecture == "x86" and config.c_compiler is not None and config.c_compiler.type == "clang":
        target = "linux-x86-clang"
    elif config.target_is_linux() and config.target_simplified_architecture == "x86":
        target = "linux-x86"
    elif config.target_is_linux() and config.target_simplified_architecture == "x64" and config.c_compiler is not None and config.c_compiler.type == "clang":
        target = "linux-x86_64-clang"
    elif config.target_is_linux() and config.target_simplified_architecture == "x64":
        target = "linux-x86_64"
    elif config.target_is_linux() and config.target_simplified_architecture == "arm64":
        target = "linux-aarch64"
    elif config.c_compiler.type == "msvc":
        configure_args.append("no-makedepend")
        configure_args.append("enable-static-vcruntime")
        if config.target_simplified_architecture == "x86":
            target = "VC-WIN32"
        elif config.target_simplified_architecture == "x64":
            target = "VC-WIN64A"
        elif config.target_simplified_architecture == "arm64":
            target = "VC-WIN64-ARM"
    elif config.target_is_emscripten():
        target = "linux-generic32"
        configure_args.extend(["no-asm", "no-threads", "no-shared", "no-apps"])
        os.environ["CC"] = "emcc"
        os.environ["CXX"] = "em++"
        os.environ["LD"] = "emcc"
        os.environ["SHLD"] = "emcc"
        os.environ["AR"] = "emar"
        os.environ["RANLIB"] = "emranlib"
        os.environ["ASM"] = ""
    
    if config.host_is_windows() and not config.target_is_windows():
        os.environ["CC"] = os.environ["CC"].replace("\\", "/")
        os.environ["CXX"] = os.environ["CXX"].replace("\\", "/")
        os.environ["AR"] = os.environ["AR"].replace("\\", "/")
        os.environ["LD"] = os.environ["LD"].replace("\\", "/")
        os.environ["SHLD"] = os.environ["SHLD"].replace("\\", "/")
        os.environ["ASM"] = os.environ["ASM"].replace("\\", "/")
    # otherwise it's too risky to guess, better stick with autodetection

    if target is not None:
        configure_args.append(target)

    if powermake.run_command(config, [perl_exe, "Configure", *configure_args]) != 0:
        raise powermake.PowerMakeRuntimeError("configure failed")

    if config.c_compiler.type == "msvc":
        if powermake.run_command(config, ["nmake"]) != 0:
            raise powermake.PowerMakeRuntimeError("build failed")
    else:
        if powermake.run_command(config, ["make", "-j8"]) != 0:
            raise powermake.PowerMakeRuntimeError("build failed")

def on_install(config: powermake.Config, install_path: T.Union[str, None]):
    if config.c_compiler.type == "msvc":
        if powermake.run_command(config, ["nmake", "install"]) != 0:
            raise powermake.PowerMakeRuntimeError("install failed")
    else:
        if powermake.run_command(config, ["make", "install"]) != 0:
            raise powermake.PowerMakeRuntimeError("install failed")

powermake.run("openssl", build_callback=on_build, install_callback=on_install)
