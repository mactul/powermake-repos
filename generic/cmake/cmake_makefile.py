import os
import shutil
import powermake
import typing as T
import powermake.package


parser = powermake.ArgumentParser()
parser.add_argument("--cmake-static", help="instruct cmake to prefer building a static lib if possible", action="store_true")
parser.add_argument("--need-libmath", help="instruct cmake to force include the libmath", action="store_true")
parser.add_argument("--dependency", metavar="DEPENDENCY", help="syntax: libname,min_ver,max_ver[,force|,any_sys_ver] ; may be given multiple time", action="append", default=[])
parser.add_argument("--mingw-dependency", metavar="DEPENDENCY", help="syntax: libname,min_ver,max_ver[,force] ; may be given multiple time", action="append", default=[])
parser.add_argument("--emscripten-cmake-flag", metavar="FLAG", help="A flag to transmit to CMake only when the target is emscripten, may be given multiple time", action="append", default=[])
parser.add_argument("--cmake-flag", metavar="FLAG", help="A flag to transmit to CMake, may be given multiple time", action="append", default=[])
parser.add_argument("--autogen-sh", help="Run `bash autogen.sh` before anything else", action="store_true")
parser.add_argument("--remove-one-subfolder", metavar="folder_name", help="If the install had an unwanted subfolder, like lib/mariadb/mariadb.so, remove this subfolder to end up with lib/mariadb.so", default=None)
parser.add_argument("--copy-tree", metavar="SRC,DEST", help="Copy a folder from the build folder to the install folder. May be given multiple times", action="append", default=[])


args_parsed = parser.parse_args()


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


def on_build(config: powermake.Config):
    if config._args_parsed.install is None:
        raise powermake.PowerMakeValueError("You should use this makefile with -r and --install")

    install_path = config._args_parsed.install

    dependencies = []

    powermake_libs_dir = os.path.abspath(os.path.join(install_path, "../../../../../"))

    if "ASM" in os.environ:
        del os.environ["ASM"]  # This might not have the same meaning for CMake

    if args_parsed.autogen_sh:
        if config.host_is_windows():
            windows_set_autotools_env(config)
        bash = shutil.which("bash") or "bash"
        if powermake.run_command(config, [bash, "autogen.sh"], cwd="..") != 0:
            raise powermake.PowerMakeRuntimeError("autogen failed")


    forced_libs: T.List[str] = []
    forced_before_libs: T.List[str] = []

    dependencies_cmdline: T.List[str] = list(args_parsed.dependency)
    if config.target_is_mingw():
        dependencies_cmdline.extend(args_parsed.mingw_dependency)
        forced_before_libs.extend(["-static-libgcc", "-static-libstdc++"])

    for dep in dependencies_cmdline:
        additional_param = ""
        count = dep.count(',')
        if count == 2:
            dep_name, dep_min_ver, dep_max_ver = dep.split(',')
        elif count == 3:
            dep_name, dep_min_ver, dep_max_ver, additional_param = dep.split(',')
            if additional_param not in ("force", "force_before", "any_sys_ver"):
                raise powermake.PowerMakeValueError("dependency syntax: libname,min_ver,max_ver[,force|,any_sys_ver]")
        else:
            raise powermake.PowerMakeValueError("dependency syntax: libname,min_ver,max_ver[,force|,any_sys_ver]")

        if dep_min_ver == 'None':
            dep_min_ver = None
        if dep_max_ver == 'None':
            dep_max_ver = None

        kwargs: T.Dict[str, T.Any] = {}
        if additional_param == "any_sys_ver":
            kwargs = {
                "any_system_version": True
            }

        lib = powermake.package.find_lib(config, dep_name, install_dir=powermake_libs_dir, min_version=dep_min_ver, max_version=dep_max_ver, **kwargs)

        if additional_param == "force":
            forced_libs.append(lib.lib_file)

        elif additional_param == "force_before":
            forced_before_libs.append(lib.lib_file)

        dependencies.append(lib)

    if args_parsed.need_libmath and (not config.target_is_windows() or config.target_is_mingw()):
        forced_libs.append("-lm")

    if len(forced_libs) > 0:
        args_parsed.cmake_flag.extend([
            f"-DCMAKE_C_STANDARD_LIBRARIES={' '.join(forced_libs)}",
            f"-DCMAKE_CXX_STANDARD_LIBRARIES={' '.join(forced_libs)}"
        ])
    if len(forced_before_libs) > 0:
        args_parsed.cmake_flag.extend([
            f"-DCMAKE_EXE_LINKER_FLAGS={' '.join(forced_before_libs)}",
            f"-DCMAKE_SHARED_LINKER_FLAGS={' '.join(forced_before_libs)}"
        ])

    print("dependencies found:", dependencies)

    if config.target_is_emscripten():
        args_parsed.cmake_flag.extend(args_parsed.emscripten_cmake_flag)

    powermake.run_cmake(config, "..", "-DCMAKE_BUILD_TYPE=Release", f"-DCMAKE_INSTALL_PREFIX={install_path}", *args_parsed.cmake_flag, prefer_static=args_parsed.cmake_static, dependencies=dependencies)
    if powermake.run_command(config, ["cmake", "--build", ".", "--config", "Release", "-j", str(os.cpu_count() or 2)]) != 0:
        raise powermake.PowerMakeRuntimeError("build failed")

def _get_recursives_deps(libs: T.List[powermake.package.Lib]) -> T.List[powermake.package.Lib]:
    deps: T.List[powermake.package.Lib] = []
    for lib in libs:
        if len(lib.dependencies) > 0:
            deps.extend(_get_recursives_deps(lib.dependencies))
        deps.append(lib)
    return deps


def on_install(config: powermake.Config, install_path: T.Union[str, None]):
    if install_path is None or not config.rebuild:
        raise powermake.PowerMakeValueError("You should use this makefile with -r and --install")
    if powermake.run_command(config, ["cmake", "--install", ".", "--prefix", install_path]) != 0:
        raise powermake.PowerMakeRuntimeError("cmake install failed")

    if args_parsed.remove_one_subfolder is not None:
        os.rename(os.path.join(install_path, "lib", args_parsed.remove_one_subfolder), os.path.join(install_path, "temp_lib"))
        shutil.rmtree(os.path.join(install_path, "lib"))
        os.rename(os.path.join(install_path, "temp_lib"), os.path.join(install_path, "lib"))
    for string in args_parsed.copy_tree:
        src, dest = string.split(',')
        dest = os.path.join(install_path, dest)
        print("copying", src, "into", dest)
        shutil.copytree(src, dest)
    
    if len(config._package_libs) > 0:
        written_deps: T.Set[str] = set()
        with open(os.path.join(install_path, "powermake_dependencies.txt"), "w") as file:
            deps = _get_recursives_deps(config._package_libs)
            for dep in deps:
                if dep.lib_file in written_deps:
                    continue
                written_deps.add(dep.lib_file)
                file.write(f"{dep.lib_file},{dep.includedir},{dep.version},{dep.soname},{dep.is_system}\n")

powermake.run("generic_cmake", build_callback=on_build, install_callback=on_install, args_parsed=args_parsed)
