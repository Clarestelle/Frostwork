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



def test_runtime_probe_runner_installs_android_wheel_with_pip(tmp_path):
    command = build_probe_command(
        "python3",
        "/tmp/cpython-android/android.py",
        "/tmp/probe-site-packages",
        native_wheel="/tmp/probe-site-packages/.wheelhouse/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "ensurepip.__file__" in code
    assert "pip_bootstrap" in code
    assert "ensurepip.bootstrap" not in code
    assert "import ensurepip, os, subprocess, sys, zipfile" in code
    assert "subprocess.run([sys.executable, '-m', 'pip', *pip_arguments]" in code
    assert "pip_environment['PYTHONPATH']" in code
    assert "if sys.executable else run_pip_in_subinterpreter()" in code
    assert "from concurrent import interpreters" in code
    assert "pip_interpreter.exec(" in code
    assert "pip_arguments_json=json.dumps(pip_arguments)" in code
    assert "json.loads(pip_arguments_json)" in code
    assert "pip_result_queue.put(main(json.loads(pip_arguments_json)))" in code
    assert "sys.modules['frostwork_android_probe'].__file__" in code
    assert "'--platform', 'android_29_arm64_v8a'" in code
    assert "device_api_level = result['runtime']['android_device_api_level']" in code
    assert "wheel_api <= device_api_level" in code
    assert "from pip._vendor.packaging.tags import android_platforms, cpython_tags" in code
    assert "from pip._vendor.packaging.utils import parse_wheel_filename" in code
    assert "android_platforms(api_level=device_api_level, abi='arm64_v8a')" in code
    assert "wheel_tags.isdisjoint(supported_tags)" in code
    assert "runtime_python == (3, 14)" in code
    assert "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success" in code
    assert "import frostwork_native_probe as native" in code



def test_runtime_probe_runner_installs_android_wheel_with_pip_target_tags():
    command = build_probe_command(
        "python3",
        "/tmp/cpython-android/android.py",
        "/tmp/probe-site-packages",
        native_wheel="/tmp/probe-site-packages/.wheelhouse/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "ensurepip.__file__" in code
    assert "pip_bootstrap" in code
    assert "ensurepip.bootstrap" not in code
    assert "import ensurepip, os, subprocess, sys, zipfile" in code
    assert "subprocess.run([sys.executable, '-m', 'pip', *pip_arguments]" in code
    assert "pip_environment['PYTHONPATH']" in code
    assert "if sys.executable else run_pip_in_subinterpreter()" in code
    assert "from concurrent import interpreters" in code
    assert "pip_interpreter.exec(" in code
    assert "pip_result_queue.put(main(pip_arguments))" in code
    assert "sys.modules['frostwork_android_probe'].__file__" in code
    assert "'--platform', 'android_29_arm64_v8a'" in code
    assert "'--python-version', '3.14'" in code
    assert "'--implementation', 'cp', '--target', probe_site" in code
    assert "pip_arguments.extend(['--abi', 'cp314'])" in code
    assert "'--target', probe_site" in code
    assert "'.wheelhouse'" in code
    assert "wheel_paths = []; " in code
    assert "wheel_paths.append(os.path.join(probe_site, '.wheelhouse'" in code
    assert "pip_arguments.extend(wheel_paths)" in code
    assert "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success" in code
    assert "import frostwork_native_probe as native" in code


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
    assert "pyyaml-6.0.4-cp314-cp314-android_29_arm64_v8a.whl" in code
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
    assert code.count("pip_arguments = ['install'") == 1
    assert "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_PYYAML=success" in code
    assert "import frostwork_native_probe as native" in code
    assert "import yaml" in code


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


def test_runtime_probe_runner_installs_official_markupsafe_android_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        markupsafe_wheel="/tmp/markupsafe/markupsafe-3.0.4-cp314-cp314-android_24_arm64_v8a.whl",
    )
    code = command[9]
    assert "'--platform', 'android_24_arm64_v8a'" in code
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
    assert code.count("pip_arguments = ['install'") == 1
    assert code.count("pip_arguments.extend(wheel_paths)") == 1
    assert "'--platform', 'android_29_arm64_v8a'" in code
    assert "'--platform', 'android_24_arm64_v8a'" in code
    assert "wheel_api <= device_api_level" in code
    assert "android_platforms(api_level=device_api_level, abi='arm64_v8a')" in code
    assert "wheel_tags.isdisjoint(supported_tags)" in code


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
    assert "frostwork_pyo3_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl" in code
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


def test_runtime_probe_runner_batches_all_android_wheels_into_one_pip_invocation():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        native_wheel="/tmp/native/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        package_wheel="/tmp/pyyaml/pyyaml-6.0.4-cp314-cp314-android_29_arm64_v8a.whl",
        markupsafe_wheel="/tmp/markupsafe/markupsafe-3.0.4-cp314-cp314-android_24_arm64_v8a.whl",
        pyo3_wheel="/tmp/pyo3/frostwork_pyo3_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        bcrypt_wheel="/tmp/bcrypt/bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert code.count("pip_arguments = ['install'") == 1
    assert code.count("pip_status = subprocess.run") == 1
    assert code.count("pip_arguments.extend(wheel_paths)") == 1
    assert "'--platform', 'android_24_arm64_v8a'" in code
    assert "'--platform', 'android_29_arm64_v8a'" in code
    assert "'--abi', 'abi3'" in code
    assert "'--abi', 'cp314'" in code
    assert "FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_MARKUPSAFE_PIP_INSTALL=success" in code
    assert "FROSTWORK_ANDROID_BCRYPT_PIP_INSTALL=success" in code


def test_runtime_probe_runner_installs_and_exercises_bcrypt_abi3_wheel():
    command = build_probe_command(
        "python3", "/tmp/cpython-android/android.py", "/tmp/probe-site-packages",
        native_wheel="/tmp/native/frostwork_native_probe-0.1.0-cp314-cp314-android_29_arm64_v8a.whl",
        bcrypt_wheel="/tmp/bcrypt/bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl",
    )
    code = command[9]
    assert "bcrypt-5.1.0-cp39-abi3-android_29_arm64_v8a.whl" in code
    assert "'--abi', 'abi3'" in code
    assert "'--abi', 'cp314'" in code
    assert "wheel_abi = 'abi3'" in code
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
