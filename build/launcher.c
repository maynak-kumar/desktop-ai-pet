// Use the adjacent isolated CPython runtime. A shortcut may start in any directory.
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <wchar.h>

typedef int (__cdecl *python_main)(int, wchar_t **);
int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command, int show) {
    wchar_t path[32768];
    DWORD n = GetModuleFileNameW(NULL, path, 32768);
    if (!n || n >= 32740 || !wcsrchr(path, L'\\')) return 1;
    wchar_t *name = wcsrchr(path, L'\\') + 1;
    wcscpy(name, L"python311.dll");
    HMODULE dll = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    python_main run = dll ? (python_main)GetProcAddress(dll, "Py_Main") : NULL;
    if (!run) {
        MessageBoxW(NULL, L"Please reinstall DesktopPetAI to restore the Python runtime.", L"DesktopPetAI", MB_ICONERROR);
        return 1;
    }
    wcscpy(name, L"run_pet.py");
    int argc = 0;
    wchar_t **args = CommandLineToArgvW(GetCommandLineW(), &argc);
    if (!args || !argc) return 1;
    wchar_t **argv = calloc(argc + 4, sizeof(wchar_t *));
    if (!argv) return 1;
    argv[0] = args[0];
    argv[1] = L"-I";
    argv[2] = L"-B";
    argv[3] = path;
    for (int i = 1; i < argc; ++i) argv[i + 3] = args[i];
    int code = run(argc + 3, argv);
    free(argv);
    LocalFree(args);
    return code;
}
