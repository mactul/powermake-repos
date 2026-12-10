import powermake
import typing as T


def on_build(config: powermake.Config):
    config.add_flags("-Wall", "-Wextra")
    config.add_shared_linker_flags("-nostdlib++")

    files = powermake.get_files("*.c")

    files = powermake.filter_files(files, "lua.c", "luac.c", "ltests.c", "onelua.c")

    if config.target_is_linux():
        config.add_defines("LUA_USE_LINUX")
        config.add_c_flags("-fPIC")

    elif config.target_is_emscripten():
        config.add_defines("LUA_USE_POSIX")
    
    elif config.target_is_windows():
        config.add_defines("_WIN32")

    elif config.target_is_macos():
        config.add_defines("LUA_USE_MACOSX")
        config.add_c_flags("-fPIC")

    elif config.target_operating_system.lower() == "ios":
        config.add_defines("LUA_USE_IOS")
        config.add_c_flags("-fPIC")

    build_shared = not config.target_is_emscripten() and not config.target_is_windows() or config.target_is_mingw()

    config.nb_total_operations = len(files) + 1 + int(build_shared)

    objects = powermake.compile_files(config, files)

    powermake.archive_files(config, objects)

    if build_shared:
        powermake.link_shared_lib(config, objects)


def on_install(config: powermake.Config, location: T.Union[str, None]):
    config.add_exported_headers(
        "lua.h",
        "luaconf.h",
        "lualib.h",
        "lauxlib.h",
    )

    powermake.default_on_install(config, location)


powermake.run("lua", build_callback=on_build, install_callback=on_install)