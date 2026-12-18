from tools.android_build.run_runtime_probe import build_probe_command


def test_runtime_probe_runner_uses_official_android_testbed_and_exact_probe():
    command = build_probe_command(
        "python3",
        "/tmp/cpython-android/android.py",
        "/tmp/probe-site-packages",
    )

    assert command[:6] == [
        "python3",
        "/tmp/cpython-android/android.py",
        "test",
        "--managed",
        "maxVersion",
        "--site-packages",
    ]
    assert command[6] == "/tmp/probe-site-packages"
    assert command[7] == "--"
    assert command[8] == "-c"
    assert "collect_runtime_facts" in command[9]
    assert "FROSTWORK_ANDROID_RUNTIME_PROBE=" in command[9]
    assert "result['validation']['passed']" in command[9]


def test_runtime_probe_runner_configures_google_apis_arm64_translation(tmp_path):
    from tools.android_build.run_runtime_probe import (
        configure_testbed_for_arm64_translation,
    )

    gradle_file = tmp_path / "build.gradle.kts"
    gradle_file.write_text(
        'create("minVersion") {\n'
        '    systemImageSource = if (apiLevel >= 30) "aosp_atd" else "default"\n'
        '}\n'
        'create("maxVersion") {\n'
        '    systemImageSource = "aosp_atd"\n'
        '}\n',
        encoding="utf-8",
    )

    configure_testbed_for_arm64_translation(gradle_file)

    result = gradle_file.read_text(encoding="utf-8")
    assert 'systemImageSource = if (apiLevel >= 30) "aosp_atd" else "default"' in result
    assert 'systemImageSource = "google_apis"' in result
    assert 'testedAbi = "arm64-v8a"' in result


def test_runtime_probe_runner_rejects_unexpected_testbed_layout(tmp_path):
    import pytest

    from tools.android_build.run_runtime_probe import (
        ProbeRunnerError,
        configure_testbed_for_arm64_translation,
    )

    gradle_file = tmp_path / "build.gradle.kts"
    gradle_file.write_text('systemImageSource = "google_apis"\n', encoding="utf-8")

    with pytest.raises(ProbeRunnerError, match="expected exactly one"):
        configure_testbed_for_arm64_translation(gradle_file)

def test_runtime_probe_command_checks_native_extension_when_requested():
    command = build_probe_command(
        "python3",
        "/tmp/cpython-android/android.py",
        "/tmp/probe-site-packages",
        native_extension=True,
    )
    assert "import frostwork_native_probe as native" in command[9]
    assert "native_info['compile_minor'] == sys.version_info.minor" in command[9]
    assert "sysconfig.get_config_var('EXT_SUFFIX')" in command[9]




def test_runtime_probe_runner_installs_android_wheel_with_pip():
    command = build_probe_command(
        "python3",
        "/tmp/cpython-android/android.py",
        "/tmp/probe-site-packages",
        native_wheel="/tmp/probe-site-packages/.wheelhouse/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_api <= device_api_level" in code
    assert "wheel_abi = 'cp314'" in code
    assert "runtime_python == (3, wheel_interpreter_minor)" in code
    assert "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success" in code
    assert "ensurepip" not in code
    assert "pip._internal" not in code
    assert "subprocess.run" not in code


def test_runtime_probe_runner_installs_android_wheel_with_pip_target_tags():
    command = build_probe_command(
        "python3",
        "/tmp/cpython-android/android.py",
        "/tmp/probe-site-packages",
        native_wheel="/tmp/probe-site-packages/.wheelhouse/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_api = int('android_29_arm64_v8a'.split('_')[1])" in code
    assert "wheel_api <= device_api_level" in code
    assert "wheel_abi = 'cp314'" in code
    assert "wheel_interpreter_minor = 14" in code
    assert "wheel_paths" not in code
    assert "pip_arguments" not in code

def test_runtime_probe_runner_rejects_unexpected_wheel_filename():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError

    with pytest.raises(ProbeRunnerError, match="unexpected native wheel filename"):
        build_probe_command(
            "python3",
            "/tmp/cpython-android/android.py",
            "/tmp/probe-site-packages",
            native_wheel="/tmp/not-a-valid-wheel.whl",
        )



def test_runtime_probe_output_requires_android_runtime_marker():
    import pytest

    from tools.android_build.run_runtime_probe import (
        ProbeRunnerError,
        validate_probe_output,
    )

    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_RUNTIME_PROBE"):
        validate_probe_output("Android testbed exited with no probe output")


def test_runtime_probe_output_requires_pip_and_native_import_markers():
    import pytest

    from tools.android_build.run_runtime_probe import (
        ProbeRunnerError,
        validate_probe_output,
    )

    runtime = "FROSTWORK_ANDROID_RUNTIME_PROBE={}"
    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_WHEEL_PIP_INSTALL"):
        validate_probe_output(
            runtime,
            require_native_extension=True,
            require_wheel_install=True,
        )

    validate_probe_output(
        runtime
        + "\\nFROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success"
        + "\\nFROSTWORK_ANDROID_NATIVE_EXTENSION={}",
        require_native_extension=True,
        require_wheel_install=True,
    )



def test_runtime_probe_runner_installs_and_exercises_pyyaml_wheel():
    command = build_probe_command(
        "python3",
        "/tmp/cpython-android/android.py",
        "/tmp/probe-site-packages",
        package_wheel="/tmp/probe-site-packages/.wheelhouse/pyyaml-6.0.4-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_api = int('android_29_arm64_v8a'.split('_')[1])" in code
    assert "wheel_abi = 'cp314'" in code
    assert "FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_PYYAML=success" in code
    assert "yaml.CLoader" in code
    assert "yaml.CDumper" in code

def test_runtime_probe_command_checks_native_extension_when_requested_even_without_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        native_extension=True,
    )
    assert "import frostwork_native_probe as native" in command[9]
    assert "FROSTWORK_ANDROID_NATIVE_EXTENSION=" in command[9]


def test_runtime_probe_runner_rejects_unexpected_native_wheel_filename():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError
    with pytest.raises(ProbeRunnerError, match="unexpected native wheel filename"):
        build_probe_command(
            "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
            native_wheel="/tmp/not-a-valid-wheel.whl",
        )



def test_runtime_probe_runner_can_install_both_android_wheels_in_one_testbed():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        native_wheel="/tmp/native/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        package_wheel="/tmp/pyyaml/pyyaml-6.0.4-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert code.count("FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success") == 1
    assert "FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_PYYAML=success" in code
    assert "import frostwork_native_probe as native" in code
    assert "import yaml" in code
    assert "pip_arguments" not in code

def test_runtime_probe_runner_retries_only_transient_infrastructure_failures():
    from types import SimpleNamespace
    from tools.android_build.run_runtime_probe import run_testbed_with_retries
    attempts, delays = [], []

    def fake_run(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            return SimpleNamespace(returncode=1, stdout="Received status code 429: Too Many Requests")
        return SimpleNamespace(returncode=0, stdout="FROSTWORK_ANDROID_RUNTIME_PROBE={}")

    result = run_testbed_with_retries(["android.py", "test"], cwd="/tmp",
                                      run=fake_run, sleep=delays.append)
    assert result.returncode == 0
    assert len(attempts) == 2
    assert delays == [5]


def test_runtime_probe_runner_retries_zero_exit_without_required_proof_markers():
    from types import SimpleNamespace
    from tools.android_build.run_runtime_probe import run_testbed_with_retries

    attempts, delays = [], []

    def fake_run(*args, **kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            # Some managed-device failures surface during teardown, after the
            # test command has returned zero but before it emits any proof.
            return SimpleNamespace(returncode=0, stdout="")
        return SimpleNamespace(
            returncode=0,
            stdout="FROSTWORK_ANDROID_RUNTIME_PROBE={}\\n"
                   "FROSTWORK_ANDROID_PYO3_EXTENSION=success",
        )

    result = run_testbed_with_retries(
        ["android.py", "test"],
        cwd="/tmp",
        required_markers=(
            "FROSTWORK_ANDROID_RUNTIME_PROBE=",
            "FROSTWORK_ANDROID_PYO3_EXTENSION=success",
        ),
        run=fake_run,
        sleep=delays.append,
    )
    assert result.returncode == 0
    assert "FROSTWORK_ANDROID_PYO3_EXTENSION=success" in result.stdout
    assert len(attempts) == 2
    assert delays == [5]


def test_runtime_probe_runner_does_not_retry_real_build_or_test_failures():
    from types import SimpleNamespace
    from tools.android_build.run_runtime_probe import run_testbed_with_retries
    attempts = []

    def fake_run(*args, **kwargs):
        attempts.append(1)
        return SimpleNamespace(returncode=1, stdout="undefined reference to yaml_parser_load")

    result = run_testbed_with_retries(["android.py", "test"], cwd="/tmp",
                                      run=fake_run, sleep=lambda _: None)
    assert result.returncode == 1
    assert len(attempts) == 1


def test_runtime_probe_output_requires_native_and_pyyaml_install_proofs():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, validate_probe_output

    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_NATIVE_EXTENSION"):
        validate_probe_output(
            "FROSTWORK_ANDROID_RUNTIME_PROBE={}\n"
            "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success\n"
            "FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success\n"
            "FROSTWORK_ANDROID_PYYAML=success",
            require_native_extension=True,
            require_wheel_install=True,
            require_pyyaml=True,
        )
    validate_probe_output(
        "FROSTWORK_ANDROID_RUNTIME_PROBE={}\n"
        "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success\n"
        "FROSTWORK_ANDROID_NATIVE_EXTENSION={}\n"
        "FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success\n"
        "FROSTWORK_ANDROID_PYYAML=success",
        require_native_extension=True,
        require_wheel_install=True,
        require_pyyaml=True,
    )



def test_runtime_probe_runner_installs_official_curl_cffi_android_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        curl_cffi_wheel="/tmp/curl/curl_cffi-0.17.1-cp314-cp314-android_24_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_api = int('android_24_arm64_v8a'.split('_')[1])" in code
    assert "FROSTWORK_ANDROID_CURL_CFFI_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_CURL_CFFI_HTTP=success" in code
    assert "curl_requests.get" in code
    assert "127.0.0.1" in code


def test_runtime_probe_output_requires_curl_cffi_install_import_and_http_proofs():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, validate_probe_output

    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_CURL_CFFI_HTTP"):
        validate_probe_output(
            "FROSTWORK_ANDROID_RUNTIME_PROBE={}\n"
            "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success\n"
            "FROSTWORK_ANDROID_CURL_CFFI_PIP_INSTALL=success\n"
            "FROSTWORK_ANDROID_CURL_CFFI=libcurl",
            require_wheel_install=True,
            require_curl_cffi=True,
        )
    validate_probe_output(
        "FROSTWORK_ANDROID_RUNTIME_PROBE={}\n"
        "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success\n"
        "FROSTWORK_ANDROID_CURL_CFFI_PIP_INSTALL=success\n"
        "FROSTWORK_ANDROID_CURL_CFFI=libcurl\n"
        "FROSTWORK_ANDROID_CURL_CFFI_HTTP=success",
        require_wheel_install=True,
        require_curl_cffi=True,
    )


def test_runtime_probe_runner_validates_pinned_curl_cffi_wheel_metadata(tmp_path):
    import zipfile
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, _validate_curl_cffi_wheel

    wheel = tmp_path / "curl_cffi-0.17.1-cp314-cp314-android_24_arm64_v8a.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("curl_cffi-0.17.1.dist-info/METADATA",
                         "Metadata-Version: 2.1\nName: curl_cffi\nVersion: 0.17.1\n")
        archive.writestr("curl_cffi-0.17.1.dist-info/WHEEL",
                         "Wheel-Version: 1.0\nTag: cp314-cp314-android_24_arm64_v8a\n")
        archive.writestr("curl_cffi-0.17.1.dist-info/RECORD", "")
        archive.writestr("curl_cffi/_wrapper.abi3.so", b"ELF fixture")
    _validate_curl_cffi_wheel(wheel)

    invalid = tmp_path / "curl_cffi-0.17.1-cp314-cp314-manylinux_2_28_aarch64.whl"
    invalid.write_bytes(wheel.read_bytes())
    with pytest.raises(ProbeRunnerError, match="unexpected curl_cffi Android wheel filename"):
        _validate_curl_cffi_wheel(invalid)


def test_runtime_probe_runner_installs_official_markupsafe_android_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        markupsafe_wheel="/tmp/markupsafe/markupsafe-3.0.4-cp314-cp314-android_24_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_api = int('android_24_arm64_v8a'.split('_')[1])" in code
    assert "FROSTWORK_ANDROID_MARKUPSAFE_PIP_INSTALL=success" in code
    assert "import markupsafe._speedups as speedups" in code
    assert "FROSTWORK_ANDROID_MARKUPSAFE=success" in code


def test_runtime_probe_runner_allows_different_android_api_wheel_tags():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        native_wheel="/tmp/native/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        markupsafe_wheel="/tmp/markupsafe/markupsafe-3.0.4-cp314-cp314-android_24_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_api = int('android_29_arm64_v8a'.split('_')[1])" in code
    assert "wheel_api = int('android_24_arm64_v8a'.split('_')[1])" in code
    assert code.count("wheel_api <= device_api_level") == 2
    assert "pip._vendor.packaging" not in code

def test_runtime_probe_output_requires_markupsafe_install_and_runtime_proofs():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, validate_probe_output

    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_MARKUPSAFE"):
        validate_probe_output(
            "FROSTWORK_ANDROID_RUNTIME_PROBE={}\\nFROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success",
            require_wheel_install=True,
            require_markupsafe=True,
        )
    validate_probe_output(
        "FROSTWORK_ANDROID_RUNTIME_PROBE={}\\nFROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success\\n"
        "FROSTWORK_ANDROID_MARKUPSAFE_PIP_INSTALL=success\\nFROSTWORK_ANDROID_MARKUPSAFE=success",
        require_wheel_install=True,
        require_markupsafe=True,
    )



def test_runtime_probe_runner_installs_and_exercises_pyo3_maturin_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        pyo3_wheel="/tmp/pyo3/frostwork_pyo3_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_api = int('android_29_arm64_v8a'.split('_')[1])" in code
    assert "wheel_abi = 'cp314'" in code
    assert "import frostwork_pyo3_probe as pyo3" in code
    assert "pyo3.native_add(19, 23) == 42" in code
    assert "FROSTWORK_ANDROID_PYO3_EXTENSION=success" in code

def test_runtime_probe_output_requires_pyo3_import_proof():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, validate_probe_output

    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_PYO3_EXTENSION"):
        validate_probe_output(
            "FROSTWORK_ANDROID_RUNTIME_PROBE={}\\n"
            "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success",
            require_wheel_install=True,
            require_pyo3=True,
        )
    validate_probe_output(
        "FROSTWORK_ANDROID_RUNTIME_PROBE={}\\n"
        "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success\\n"
        "FROSTWORK_ANDROID_PYO3_EXTENSION=success",
        require_wheel_install=True,
        require_pyo3=True,
    )


def test_runtime_probe_runner_prefers_google_maven_central_mirror(tmp_path):
    from tools.android_build.run_runtime_probe import configure_testbed_maven_central_mirror

    settings = tmp_path / "settings.gradle.kts"
    settings.write_text(
        "pluginManagement {\n"
        "    repositories {\n"
        "        google()\n"
        "        mavenCentral()\n"
        "        gradlePluginPortal()\n"
        "    }\n"
        "}\n"
        "dependencyResolutionManagement {\n"
        "    repositories {\n"
        "        google()\n"
        "        mavenCentral()\n"
        "    }\n"
        "}\n",
        encoding="utf-8",
    )

    configure_testbed_maven_central_mirror(settings)
    configure_testbed_maven_central_mirror(settings)

    result = settings.read_text(encoding="utf-8")
    mirror = 'maven { url = uri("https://maven-central.storage-download.googleapis.com/maven2/") }'
    assert result.count(mirror) == 2
    assert result.count("mavenCentral()") == 2
    assert result.count("google()") == 2
    assert "gradlePluginPortal()" in result
    assert result.index(mirror) < result.index("mavenCentral()")


def test_runtime_probe_runner_rejects_unexpected_gradle_repository_layout(tmp_path):
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, configure_testbed_maven_central_mirror

    settings = tmp_path / "settings.gradle.kts"
    settings.write_text("repositories {\n    mavenCentral()\n}\n", encoding="utf-8")

    with pytest.raises(ProbeRunnerError, match="exactly two standard mavenCentral"):
        configure_testbed_maven_central_mirror(settings)



def test_runtime_probe_runner_batches_all_android_wheels_into_one_host_pip_invocation(tmp_path):
    from types import SimpleNamespace
    from tools.android_build.run_runtime_probe import install_android_wheels_with_host_pip

    wheel_names = (
        "frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        "pyyaml-6.0.4-cp314-cp314-android_29_arm64_v8a.whl",
        "markupsafe-3.0.4-cp314-cp314-android_24_arm64_v8a.whl",
        "frostwork_pyo3_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        "bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl",
    )
    wheel_paths = []
    for name in wheel_names:
        path = tmp_path / name
        path.write_bytes(b"wheel fixture")
        wheel_paths.append(path)

    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="host pip installation passed\n")

    install_android_wheels_with_host_pip(
        "python3", tmp_path / "site-packages", wheel_paths, run=fake_run
    )

    assert len(calls) == 1
    command, kwargs = calls[0]
    assert command[:4] == ["python3", "-m", "pip", "install"]
    assert "--no-index" in command
    assert "--no-deps" in command
    assert "--only-binary=:all:" in command
    assert "--target" in command
    assert command.count("--platform") == 2
    assert "android_24_arm64_v8a" in command
    assert "android_29_arm64_v8a" in command
    assert command.count("--abi") == 2
    assert "abi3" in command
    assert "cp314" in command
    assert all(any(argument.endswith(name) for argument in command) for name in wheel_names)
    assert kwargs["check"] is False
    assert kwargs["text"] is True


def test_runtime_probe_runner_installs_and_exercises_bcrypt_abi3_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        native_wheel="/tmp/native/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        bcrypt_wheel="/tmp/bcrypt/bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl" not in code
    assert "wheel_abi = 'abi3'" in code
    assert "wheel_interpreter_minor = 9" in code
    assert "runtime_python[1] >= wheel_interpreter_minor" in code
    assert "bcrypt.hashpw(password, bcrypt.gensalt(rounds=4))" in code
    assert "bcrypt.checkpw(password, hashed)" in code
    assert "bcrypt.checkpw(b'wrong-password', hashed)" in code
    assert "FROSTWORK_ANDROID_BCRYPT_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_BCRYPT=success" in code

def test_runtime_probe_output_requires_bcrypt_install_and_hash_proofs():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, validate_probe_output

    runtime = "FROSTWORK_ANDROID_RUNTIME_PROBE={}\\nFROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success"
    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_BCRYPT_PIP_INSTALL"):
        validate_probe_output(runtime, require_wheel_install=True, require_bcrypt=True)
    validate_probe_output(
        runtime + "\\nFROSTWORK_ANDROID_BCRYPT_PIP_INSTALL=success\\nFROSTWORK_ANDROID_BCRYPT=success",
        require_wheel_install=True,
        require_bcrypt=True,
    )


def test_runtime_probe_runner_installs_and_exercises_certifi_universal_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        cffi_wheel="/tmp/cffi/cffi-2.1.1-cp314-cp314-android_29_arm64_v8a.whl",
        certifi_wheel="/tmp/certifi/certifi-2026.10.19-py3-none-any.whl",
    )
    code = command[9]
    assert "import certifi, os" in code
    assert "certifi.__version__ == '2026.10.19'" in code
    assert "os.path.isfile(certifi.where())" in code
    assert "FROSTWORK_ANDROID_CERTIFI=success" in code
    assert "FROSTWORK_ANDROID_CERTIFI_PIP_INSTALL=success" in code


def test_runtime_probe_runner_installs_and_exercises_cffi_with_pycparser():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        cffi_wheel="/tmp/cffi/cffi-2.1.1-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "wheel_abi = 'cp314'" in code
    assert "FROSTWORK_ANDROID_CFFI_PIP_INSTALL=success" in code
    assert "import cffi, pycparser" in code
    assert "cffi.__version__ == '2.1.1'" in code
    assert "pycparser.__version__ == '3.12'" in code
    assert "ffi.dlopen(None)" in code
    assert "libc.abs(-142) == 142" in code
    assert "FROSTWORK_ANDROID_CFFI_DLOPEN=success" in code


def test_runtime_probe_output_requires_certifi_install_and_path_proofs():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, validate_probe_output

    runtime = "FROSTWORK_ANDROID_RUNTIME_PROBE={}\\nFROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success"
    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_CERTIFI_PIP_INSTALL"):
        validate_probe_output(runtime, require_wheel_install=True, require_certifi=True)
    validate_probe_output(
        runtime + "\\nFROSTWORK_ANDROID_CERTIFI_PIP_INSTALL=success\\nFROSTWORK_ANDROID_CERTIFI=success",
        require_wheel_install=True, require_certifi=True,
    )


def test_runtime_probe_output_requires_cffi_install_and_dlopen_proofs():
    import pytest
    from tools.android_build.run_runtime_probe import ProbeRunnerError, validate_probe_output

    runtime = "FROSTWORK_ANDROID_RUNTIME_PROBE={}\\nFROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success"
    with pytest.raises(ProbeRunnerError, match="FROSTWORK_ANDROID_CFFI_PIP_INSTALL"):
        validate_probe_output(runtime, require_wheel_install=True, require_cffi=True)
    validate_probe_output(
        runtime + "\\nFROSTWORK_ANDROID_CFFI_PIP_INSTALL=success"
        + "\\nFROSTWORK_ANDROID_CFFI_DLOPEN=success",
        require_wheel_install=True,
        require_cffi=True,
    )


def test_runtime_probe_installer_accepts_only_pinned_certifi_universal_wheel(tmp_path):
    import zipfile
    import pytest
    from types import SimpleNamespace
    from tools.android_build.run_runtime_probe import ProbeRunnerError, install_android_wheels_with_host_pip

    cffi = tmp_path / "cffi-2.1.1-cp314-cp314-android_29_arm64_v8a.whl"
    cffi.write_bytes(b"native wheel fixture")
    certifi = tmp_path / "certifi-2026.10.19-py3-none-any.whl"
    with zipfile.ZipFile(certifi, "w") as archive:
        archive.writestr("certifi/__init__.py", "__version__ = '2026.10.19'\n")
        archive.writestr("certifi-2026.10.19.dist-info/METADATA", "Name: certifi\nVersion: 2026.10.19\n")
        archive.writestr("certifi-2026.10.19.dist-info/WHEEL", "Wheel-Version: 1.0\nTag: py3-none-any\n")
    calls = []
    def fake_run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="installed\n")
    install_android_wheels_with_host_pip("python3", tmp_path / "site", [cffi, certifi], run=fake_run)
    assert str(certifi) in calls[0]
    assert "--no-deps" in calls[0]
    bad = tmp_path / "certifi-2026.10.18-py3-none-any.whl"
    bad.write_bytes(certifi.read_bytes())
    with pytest.raises(ProbeRunnerError, match="unexpected certifi wheel filename"):
        install_android_wheels_with_host_pip("python3", tmp_path / "site", [cffi, bad], run=fake_run)


def test_runtime_probe_installer_accepts_only_pinned_pycparser_universal_wheel(tmp_path):
    import zipfile
    import pytest
    from types import SimpleNamespace
    from tools.android_build.run_runtime_probe import (
        ProbeRunnerError,
        install_android_wheels_with_host_pip,
    )

    cffi = tmp_path / "cffi-2.1.1-cp314-cp314-android_29_arm64_v8a.whl"
    cffi.write_bytes(b"native wheel fixture")
    pycparser = tmp_path / "pycparser-3.12-py3-none-any.whl"
    with zipfile.ZipFile(pycparser, "w") as archive:
        archive.writestr("pycparser/__init__.py", "__version__ = '3.12'\n")
        archive.writestr("pycparser-3.12.dist-info/METADATA", "Name: pycparser\nVersion: 3.12\n")
        archive.writestr("pycparser-3.12.dist-info/WHEEL", "Wheel-Version: 1.0\nTag: py3-none-any\n")

    calls = []
    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0, stdout="installed\n")

    install_android_wheels_with_host_pip(
        "python3", tmp_path / "site-packages", [cffi, pycparser], run=fake_run,
    )
    command, _ = calls[0]
    assert str(cffi) in command
    assert str(pycparser) in command
    assert "--no-deps" in command
    assert command.count("--platform") == 1
    assert "android_29_arm64_v8a" in command

    bad = tmp_path / "pycparser-3.11-py3-none-any.whl"
    bad.write_bytes(pycparser.read_bytes())
    with pytest.raises(ProbeRunnerError, match="unexpected pycparser wheel filename"):
        install_android_wheels_with_host_pip(
            "python3", tmp_path / "site-packages", [cffi, bad], run=fake_run,
        )
