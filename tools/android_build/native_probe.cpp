#define PY_SSIZE_T_CLEAN
#include <Python.h>

#include <numeric>
#include <string>
#include <vector>

static PyObject *build_info(PyObject *, PyObject *) {
    const std::vector<int> values{14, 15, 16};
    const int checksum = std::accumulate(values.begin(), values.end(), 0);
    const std::string language = "c++17";
    return Py_BuildValue(
        "{s:s,s:i,s:i,s:s,s:i}",
        "runtime_version", Py_GetVersion(),
        "compile_major", PY_MAJOR_VERSION,
        "compile_minor", PY_MINOR_VERSION,
        "source_language", language.c_str(),
        "stl_checksum", checksum
    );
}

static PyMethodDef methods[] = {
    {"build_info", build_info, METH_NOARGS, "Return CPython ABI and C++17 runtime facts."},
    {nullptr, nullptr, 0, nullptr}
};

static PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    "frostwork_native_probe",
    "Frostwork Android ARM64 C++17 extension proof.",
    -1,
    methods
};

PyMODINIT_FUNC PyInit_frostwork_native_probe() {
    return PyModule_Create(&module);
}
