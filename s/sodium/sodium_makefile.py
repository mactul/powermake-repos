import os
import shlex
import shutil
import powermake
import typing as T


def windows_set_autotools_env(config: powermake.Config) -> None:
    os.environ["PATH"] = f"C:\\msys64\\usr\\bin{os.pathsep}{os.environ['PATH']}"

    if shutil.which("bash") is not None and shutil.which("autoreconf") is not None:
        return

    if not os.path.exists("C:\\msys64\\usr\\bin\\bash.exe"):
        if powermake.run_command(config, ["winget", "install", "--disable-interactivity", "--source", "winget", "--accept-package-agreements", "--accept-source-agreements", "-e", "--id", "MSYS2.MSYS2"]) != 0:
                raise powermake.PowerMakeRuntimeError("Unable to install msys2 Bash, required to run autogen.sh")
    if not os.path.exists("C:\\msys64\\usr\\bin\\autoreconf"):
        if powermake.run_command(config, ["pacman", "-S", "--needed", "--noconfirm", "autotools", "git"]) != 0:
            raise powermake.PowerMakeRuntimeError("Unable to install msys2 autotools, required to run autogen.sh")

msvc_platform: T.Union[str, None] = None

def on_build(config: powermake.Config):
    global msvc_platform

    if config._args_parsed.install is None:
        raise powermake.PowerMakeValueError("You should use this makefile with -r and --install")

    install_path = config._args_parsed.install

    if config.host_is_windows() and not config.target_is_windows():
        install_path = install_path.replace('\\', '/')


    del os.environ["LD"]
    del os.environ["SHLD"]

    if config.host_is_windows():
        windows_set_autotools_env(config)
    bash = shutil.which("bash") or "bash"
    if powermake.run_command(config, [bash, "autogen.sh"]) != 0:
        raise powermake.PowerMakeRuntimeError("autogen failed")


    if isinstance(config.c_compiler, powermake.compilers.CompilerGNU):
        ret, content = powermake.run_command_get_output(config, [config.c_compiler.path, "-dumpmachine"])
        if ret == 0:
            host = content.decode().strip()
        else:
            host = ""

        if config.host_simplified_architecture == "x64" and config.target_simplified_architecture == "x86":
            os.environ["CFLAGS"] = shlex.join(config.c_compiler.translate_flags(["-m32"]))

        if config.host_is_windows() and not config.target_is_windows():
            os.environ["CC"] = os.environ["CC"].replace("\\", "/")
            os.environ["CXX"] = os.environ["CXX"].replace("\\", "/")
            os.environ["AR"] = os.environ["AR"].replace("\\", "/")
            os.environ["ASM"] = os.environ["ASM"].replace("\\", "/")

        if powermake.run_command(config, [bash, "configure", f"--host={host}", f"--prefix={install_path}", f"--exec-prefix={install_path}"]) != 0:
            raise powermake.PowerMakeRuntimeError("configure failed")

        if powermake.run_command(config, ["make", "-j8"]) != 0:
            raise powermake.PowerMakeRuntimeError("build failed")
    elif isinstance(config.c_compiler, powermake.compilers.CompilerMSVC):
        platform_map = {
            "x64": "x64",
            "x86": "Win32",
            "arm64": "ARM64"
        }
        if config.target_simplified_architecture in platform_map:
            msvc_platform = platform_map[config.target_simplified_architecture]
        else:
            raise powermake.PowerMakeRuntimeError("unknown architecture for MSVC")

        if powermake.run_command(config, ["msbuild", "/m", "/v:n", "/p:Configuration=DynRelease", f"/p:Platform={msvc_platform}", "builds/msvc/vs2026/libsodium.sln"]) != 0:
            raise powermake.PowerMakeRuntimeError("build failed")
    else:
        raise powermake.PowerMakeRuntimeError("No known way to compile libsodium for your compiler")


def on_install(config: powermake.Config, install_path: T.Union[str, None]):
    if install_path is None or not config.rebuild:
        raise powermake.PowerMakeValueError("You should use this makefile with -r and --install")

    if msvc_platform is None:
        if powermake.run_command(config, ["make", "install"]) != 0:
            shutil.rmtree(install_path, ignore_errors=True)
            raise powermake.PowerMakeRuntimeError("install failed")
    else:
        shutil.copytree("./src/libsodium/include/", os.path.join(install_path, "include"))
        dirs = os.listdir(f"./bin/{msvc_platform}/Release/")
        if len(dirs) != 1:
            shutil.rmtree(install_path, ignore_errors=True)
            raise powermake.PowerMakeRuntimeError("install failed")
        shutil.copytree(f"./bin/{msvc_platform}/Release/{dirs[0]}/dynamic", os.path.join(install_path, "lib"))

powermake.run("sodium", build_callback=on_build, install_callback=on_install)
