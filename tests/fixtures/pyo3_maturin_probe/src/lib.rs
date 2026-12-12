use pyo3::prelude::*;

#[pyfunction]
fn native_add(left: i64, right: i64) -> i64 {
    left + right
}

#[pymodule]
fn frostwork_pyo3_probe(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(native_add, module)?)?;
    Ok(())
}
