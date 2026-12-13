#define PY_SSIZE_T_CLEAN
#include <Python.h>

static PyObject *build_info(PyObject *self, PyObject *args) {
    return Py_BuildValue(
        "{s:s,s:i,s:i}",
        "runtime_version", Py_GetVersion(),
        "compile_major", PY_MAJOR_VERSION,
        "compile_minor", PY_MINOR_VERSION
    );
}

static PyMethodDef methods[] = {
    {"build_info", build_info, METH_NOARGS, "Return the CPython ABI used to build this probe."},
    {NULL, NULL, 0, NULL}
};

static struct PyModuleDef module = {
    PyModuleDef_HEAD_INIT,
    "frostwork_native_probe",
    "Minimal Android ARM64 native-extension proof.",
    -1,
    methods
};

PyMODINIT_FUNC PyInit_frostwork_native_probe(void) {
    return PyModule_Create(&module);
}
