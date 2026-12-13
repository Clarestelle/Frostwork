"""Run the ABI probe and optional native-extension proof in CPython's Android testbed."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory


class ProbeRunnerError(ValueError):
    """Raised when an Android runtime package cannot be prepared for probing."""


def extract_release(archive_path: str | Path, destination: str | Path) -> Path:
    """Safely extract a python.org Android package and return its release root."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, mode="r:gz") as bundle:
        for member in bundle.getmembers():
            path = PurePosixPath(member.name)
            if path.is_absolute() or ".." in path.parts:
                raise ProbeRunnerError(f"unsafe path in Android runtime archive: {member.name}")
        bundle.extractall(destination, filter="data")
    candidates = [
        path.parent for path in destination.rglob("android.py")
        if path.is_file() and (path.parent / "prefix").is_dir()
        and (path.parent / "testbed" / "app" / "build.gradle.kts").is_file()
    ]
    if len(candidates) != 1:
        raise ProbeRunnerError(
            "expected exactly one release root containing android.py, prefix/, "
            f"and testbed/app/build.gradle.kts; found {len(candidates)}"
        )
    return candidates[0]


def configure_testbed_for_arm64_translation(build_gradle_path: str | Path) -> None:
    """Use Google APIs x86_64 with ARM64 translation for the managed testbed."""
    build_gradle_path = Path(build_gradle_path)
    lines = build_gradle_path.read_text(encoding="utf-8").splitlines()
    matches = [i for i, line in enumerate(lines) if line.strip() == 'systemImageSource = "aosp_atd"']
    if len(matches) != 1:
        raise ProbeRunnerError(
            "expected exactly one maxVersion AOSP ATD systemImageSource "
            f"setting in {build_gradle_path}; found {len(matches)}"
        )
    index = matches[0]
    indent = lines[index][: len(lines[index]) - len(lines[index].lstrip())]
    lines[index:index + 1] = [
        f'{indent}systemImageSource = "google_apis"',
        f'{indent}testedAbi = "arm64-v8a"',
    ]
    build_gradle_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def configure_testbed_maven_central_mirror(settings_gradle_path: str | Path) -> None:
    """Prefer Google's Maven Central mirror before the rate-limited canonical endpoint."""
    settings_gradle_path = Path(settings_gradle_path)
    content = settings_gradle_path.read_text(encoding="utf-8")
    mirror_line = '        maven { url = uri("https://maven-central.storage-download.googleapis.com/maven2/") }\n'
    mirror_count = content.count(mirror_line)
    if mirror_count == 2:
        return
    if mirror_count != 0 or content.count("        mavenCentral()\n") != 2:
        raise ProbeRunnerError(
            "expected exactly two standard mavenCentral() repository entries "
            f"in {settings_gradle_path}; refusing to rewrite an unexpected Gradle settings file"
        )
    content = content.replace("        mavenCentral()\n", mirror_line + "        mavenCentral()\n")
    settings_gradle_path.write_text(content, encoding="utf-8")


def build_probe_command(
    python_executable: str,
    android_launcher: str | Path,
    site_packages: str | Path,
    *,
    native_extension: bool = False,
    native_wheel: str | Path | None = None,
    package_wheel: str | Path | None = None,
    markupsafe_wheel: str | Path | None = None,
    pyo3_wheel: str | Path | None = None,
    bcrypt_wheel: str | Path | None = None,
) -> list[str]:
    """Build the official testbed invocation for runtime and optional C-extension probes."""
    probe_code = (
        "import json; "
        "from frostwork_android_probe import collect_runtime_facts; "
        "result = collect_runtime_facts(); "
        "device_api_level = result['runtime']['android_device_api_level']; "
        "print('FROSTWORK_ANDROID_RUNTIME_PROBE=' + json.dumps(result, sort_keys=True)); "
        "assert result['validation']['passed'], result['validation']['errors']; "
    )
    selected_wheels = []
    for wheel_kind, selected_wheel in (("native", native_wheel), ("package", package_wheel), ("markupsafe", markupsafe_wheel), ("pyo3", pyo3_wheel), ("bcrypt", bcrypt_wheel)):
        if selected_wheel is None:
            continue
        wheel_match = re.fullmatch(
            r"(?:frostwork_native_probe-0\.1\.0|pyyaml-6\.0\.4|markupsafe-3\.0\.4|frostwork_pyo3_probe-0\.1\.0|bcrypt-5\.1\.0)-(cp3\d+)-(cp3\d+|abi3)-(android_\d+_arm64_v8a)\.whl",
            Path(selected_wheel).name,
        )
        if not wheel_match or (wheel_match.group(2) != "abi3" and wheel_match.group(1) != wheel_match.group(2)):
            raise ProbeRunnerError(f"unexpected native wheel filename: {Path(selected_wheel).name}")
        selected_wheels.append((wheel_kind, wheel_match, Path(selected_wheel).name))
    if selected_wheels:
        exact_wheel_abis = {match.group(1) for _, match, _ in selected_wheels if match.group(2) != "abi3"}
        if len(exact_wheel_abis) != 1:
            raise ProbeRunnerError("at least one matching CPython-specific wheel is required to establish the Android runtime version")
        wheel_python = next(iter(exact_wheel_abis))
        python_version = f"{wheel_python[2]}.{wheel_python[3:]}"
        probe_code += (
            "import ensurepip, os, subprocess, sys, zipfile; "
            "from pathlib import Path, PurePosixPath; "
            "probe_site = os.path.dirname(os.path.abspath(sys.modules['frostwork_android_probe'].__file__)); "
            "bundled_dir = Path(ensurepip.__file__).parent / '_bundled'; "
            "pip_wheels = sorted(bundled_dir.glob('pip-*.whl')); "
            "assert len(pip_wheels) == 1, f'expected one bundled pip wheel: {pip_wheels}'; "
            "pip_bootstrap = os.path.join(probe_site, '.pip-bootstrap'); "
            "os.makedirs(pip_bootstrap, exist_ok=True); "
            "pip_archive = zipfile.ZipFile(pip_wheels[0]); "
            "pip_names = pip_archive.namelist(); "
            "assert all(not PurePosixPath(name).is_absolute() and '..' not in PurePosixPath(name).parts and not (len(name) > 1 and name[1] == ':') for name in pip_names), 'unsafe bundled pip wheel path'; "
            "pip_archive.extractall(pip_bootstrap); pip_archive.close(); "
            "sys.path.insert(0, pip_bootstrap); "
            
            "from pip._vendor.packaging.tags import android_platforms, cpython_tags; "
            "from pip._vendor.packaging.utils import parse_wheel_filename; "
            "pip_environment = os.environ.copy(); "
            "pip_environment['PYTHONPATH'] = pip_bootstrap + (os.pathsep + pip_environment['PYTHONPATH'] if pip_environment.get('PYTHONPATH') else ''); "
        )
        pip_platforms = sorted({match.group(3) for _, match, _ in selected_wheels})
        pip_abis = sorted({match.group(2) for _, match, _ in selected_wheels})
        probe_code += (
            "wheel_paths = []; "
        )
        for wheel_kind, wheel_match, wheel_filename in selected_wheels:
            wheel_platform = wheel_match.group(3)
            probe_code += (
                "wheel_api = int(" + repr(wheel_platform) + ".split('_')[1]); "
                "assert wheel_api <= device_api_level, f'wheel requires Android API {wheel_api}, device API is {device_api_level}'; "
                "runtime_python = tuple(sys.version_info[:2]); "
                "wheel_abi = " + repr(wheel_match.group(2)) + "; "
                "wheel_interpreter_minor = " + repr(int(wheel_match.group(1)[3:])) + "; "
                "assert (runtime_python[0] == 3 and runtime_python[1] >= wheel_interpreter_minor) if wheel_abi == 'abi3' else runtime_python == (" + repr(int(python_version.split('.')[0])) + ", " + repr(int(python_version.split('.')[1])) + "), f'wheel CPython target does not match runtime: {runtime_python}'; "
                "supported_platforms = tuple(android_platforms(api_level=device_api_level, abi='arm64_v8a')); "
                "supported_tags = set(cpython_tags(python_version=runtime_python, abis=(wheel_abi,), platforms=supported_platforms)); "
                "_, _, _, wheel_tags = parse_wheel_filename(" + repr(wheel_filename) + "); "
                "assert not wheel_tags.isdisjoint(supported_tags), f'incompatible Android wheel tags: {wheel_tags}'; "
                "wheel_paths.append(os.path.join(probe_site, '.wheelhouse', " + repr(wheel_filename) + ")); "
            )
        probe_code += (
            "pip_arguments = ['install', '--no-index', '--no-deps', "
            "'--python-version', " + repr(python_version) + ", '--implementation', 'cp', '--target', probe_site]; "
        )
        for platform in pip_platforms:
            probe_code += "pip_arguments.extend(['--platform', " + repr(platform) + "]); "
        for abi in pip_abis:
            probe_code += "pip_arguments.extend(['--abi', " + repr(abi) + "]); "
        probe_code += (
            "pip_arguments.extend(wheel_paths); \n"
            "def run_pip_in_subinterpreter():\n"
            "    from concurrent import interpreters\n"
            "    pip_interpreter = interpreters.create()\n"
            "    pip_result_queue = interpreters.create_queue()\n"
            "    pip_interpreter.prepare_main(pip_bootstrap=pip_bootstrap, pip_arguments_json=json.dumps(pip_arguments), pip_result_queue=pip_result_queue)\n"
            "    try:\n"
            "        pip_interpreter.exec('import json, sys; sys.path.insert(0, pip_bootstrap); from pip._internal.cli.main import main; pip_result_queue.put(main(json.loads(pip_arguments_json)))')\n"
            "        return pip_result_queue.get()\n"
            "    finally:\n"
            "        pip_interpreter.close()\n"
            "pip_status = subprocess.run([sys.executable, '-m', 'pip', *pip_arguments], env=pip_environment, check=False).returncode if sys.executable else run_pip_in_subinterpreter(); "
            "assert pip_status == 0, 'pip install failed for Android wheel batch: ' + str(pip_status); "
            "print('FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success'); "
        )
        if any(kind == "package" for kind, _, _ in selected_wheels):
            probe_code += "print('FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success'); "
        if any(kind == "markupsafe" for kind, _, _ in selected_wheels):
            probe_code += "print('FROSTWORK_ANDROID_MARKUPSAFE_PIP_INSTALL=success'); "
        if any(kind == "bcrypt" for kind, _, _ in selected_wheels):
            probe_code += "print('FROSTWORK_ANDROID_BCRYPT_PIP_INSTALL=success'); "
    if native_extension or native_wheel is not None:
        probe_code += (
            "import sys, sysconfig; "
            "import frostwork_native_probe as native; "
            "native_info = native.build_info(); "
            "assert native_info['compile_major'] == sys.version_info.major; "
            "assert native_info['compile_minor'] == sys.version_info.minor; "
            "assert native_info['runtime_version'].startswith('.'.join(map(str, sys.version_info[:2])) + '.'); "
            "assert native.__file__.endswith(sysconfig.get_config_var('EXT_SUFFIX')); "
            "print('FROSTWORK_ANDROID_NATIVE_EXTENSION=' + json.dumps(native_info, sort_keys=True)); "
        )
    if package_wheel is not None:
        probe_code += (
            "import yaml; "
            "assert yaml.__version__ == '6.0.4', yaml.__version__; "
            "assert getattr(yaml, '__with_libyaml__', False), 'PyYAML C extension is not active'; "
            "sample = {'frostwork': {'target': 'android-arm64', 'python': sys.version_info.minor}}; "
            "encoded = yaml.dump(sample, Dumper=yaml.CDumper); "
            "decoded = yaml.load(encoded, Loader=yaml.CLoader); "
            "assert decoded == sample, (encoded, decoded); "
            "print('FROSTWORK_ANDROID_PYYAML=success'); "
        )
    if pyo3_wheel is not None:
        probe_code += (
            "import frostwork_pyo3_probe as pyo3; "
            "assert pyo3.native_add(19, 23) == 42; "
            "print('FROSTWORK_ANDROID_PYO3_EXTENSION=success'); "
        )
    if bcrypt_wheel is not None:
        probe_code += (
            "import bcrypt; "
            "assert bcrypt.__version__ == '5.1.0', bcrypt.__version__; "
            "password = b'frostwork-android-bcrypt-check'; "
            "hashed = bcrypt.hashpw(password, bcrypt.gensalt(rounds=4)); "
            "assert bcrypt.checkpw(password, hashed), 'bcrypt rejected its own password hash'; "
            "assert not bcrypt.checkpw(b'wrong-password', hashed), 'bcrypt accepted an incorrect password'; "
            "print('FROSTWORK_ANDROID_BCRYPT=success'); "
        )
    if markupsafe_wheel is not None:
        probe_code += (
            "import sysconfig; import markupsafe; "
            "from markupsafe import Markup, escape; "
            "import markupsafe._speedups as speedups; "
            "assert str(escape('<tag>')) == '&lt;tag&gt;'; "
            "assert isinstance(Markup('<b>safe</b>'), Markup); "
            "assert speedups.__file__.endswith(sysconfig.get_config_var('EXT_SUFFIX')); "
            "print('FROSTWORK_ANDROID_MARKUPSAFE=success'); "
        )
    probe_code += "raise SystemExit(0)"
    return [
        python_executable, str(android_launcher), "test", "--managed", "maxVersion",
        "--site-packages", str(site_packages), "--", "-c", probe_code,
    ]


def required_probe_markers(
    *,
    require_native_extension: bool = False,
    require_wheel_install: bool = False,
    require_pyyaml: bool = False,
    require_markupsafe: bool = False,
    require_pyo3: bool = False,
    require_bcrypt: bool = False,
) -> tuple[str, ...]:
    """Return every proof marker required for the selected Android runtime checks."""
    required = ["FROSTWORK_ANDROID_RUNTIME_PROBE="]
    if require_wheel_install:
        required.append("FROSTWORK_ANDROID_WHEEL_PIP_INSTALL=success")
    if require_native_extension:
        required.append("FROSTWORK_ANDROID_NATIVE_EXTENSION=")
    if require_pyyaml:
        required.extend((
            "FROSTWORK_ANDROID_PYYAML_PIP_INSTALL=success",
            "FROSTWORK_ANDROID_PYYAML=success",
        ))
    if require_markupsafe:
        required.extend((
            "FROSTWORK_ANDROID_MARKUPSAFE_PIP_INSTALL=success",
            "FROSTWORK_ANDROID_MARKUPSAFE=success",
        ))
    if require_pyo3:
        required.append("FROSTWORK_ANDROID_PYO3_EXTENSION=success")
    if require_bcrypt:
        required.extend((
            "FROSTWORK_ANDROID_BCRYPT_PIP_INSTALL=success",
            "FROSTWORK_ANDROID_BCRYPT=success",
        ))
    return tuple(required)


def validate_probe_output(
    output: str,
    *,
    require_native_extension: bool = False,
    require_wheel_install: bool = False,
    require_pyyaml: bool = False,
    require_markupsafe: bool = False,
    require_pyo3: bool = False,
    require_bcrypt: bool = False,
) -> None:
    """Fail closed unless the Android testbed emitted every requested proof marker."""
    required = required_probe_markers(
        require_native_extension=require_native_extension,
        require_wheel_install=require_wheel_install,
        require_pyyaml=require_pyyaml,
        require_markupsafe=require_markupsafe,
        require_pyo3=require_pyo3,
        require_bcrypt=require_bcrypt,
    )
    missing = [marker for marker in required if marker not in output]
    if missing:
        raise ProbeRunnerError(
            "Android testbed exited without required proof marker(s): "
            + ", ".join(missing)
        )


def is_transient_testbed_failure(output: str) -> bool:
    """Recognize infrastructure failures that are safe to retry, not build/test failures."""
    lowered = output.lower()
    return any(marker in lowered for marker in (
        "status code 429", "http 429", "too many requests",
        "adb: device offline", "error: closed",
    ))


def run_testbed_with_retries(
    command: list[str], *, cwd: str | Path, max_attempts: int = 3,
    required_markers: tuple[str, ...] = (),
    run=subprocess.run, sleep=time.sleep,
):
    """Retry transient transport errors and zero-exit runs missing runtime proof."""
    for attempt in range(max_attempts):
        completed = run(command, cwd=cwd, check=False,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        output = completed.stdout or ""
        if output:
            print(output, end="" if output.endswith("\\n") else "\\n")
        missing = [marker for marker in required_markers if marker not in output]
        missing_proof = completed.returncode == 0 and bool(missing)
        if completed.returncode == 0 and not missing:
            return completed
        if not missing_proof and not is_transient_testbed_failure(output):
            return completed
        if attempt + 1 < max_attempts:
            delay = 5 * (2 ** attempt)
            reason = (
                "missing runtime proof marker(s): " + ", ".join(missing)
                if missing_proof else "transient Android testbed infrastructure failure"
            )
            print(
                f"{reason} (attempt {attempt + 1}/{max_attempts}); "
                f"retrying in {delay}s."
            )
            sleep(delay)
    return completed


def run_runtime_probe(
    archive_path: str | Path,
    probe_path: str | Path,
    *,
    python_executable: str | None = None,
    temp_dir: str | Path,
    native_extension_path: str | Path | None = None,
    native_wheel_path: str | Path | None = None,
    package_wheel_path: str | Path | None = None,
    markupsafe_wheel_path: str | Path | None = None,
    pyo3_wheel_path: str | Path | None = None,
    bcrypt_wheel_path: str | Path | None = None,
) -> None:
    """Run runtime and optional native-extension checks inside the Android testbed."""
    python_executable = python_executable or sys.executable
    temp_dir = Path(temp_dir)
    release_dir = temp_dir / "release"
    release_dir.mkdir(parents=True, exist_ok=True)
    release_root = extract_release(archive_path, release_dir)
    configure_testbed_for_arm64_translation(
        release_root / "testbed" / "app" / "build.gradle.kts"
    )
    configure_testbed_maven_central_mirror(
        release_root / "testbed" / "settings.gradle.kts"
    )
    site_packages = temp_dir / "probe-site-packages"
    site_packages.mkdir(parents=True, exist_ok=True)
    shutil.copy2(probe_path, site_packages / "frostwork_android_probe.py")
    if native_extension_path is not None and any(path is not None for path in (native_wheel_path, package_wheel_path, markupsafe_wheel_path, pyo3_wheel_path, bcrypt_wheel_path)):
        raise ProbeRunnerError("--native-extension cannot be combined with wheel installation")
    if native_extension_path is not None:
        native_extension_path = Path(native_extension_path)
        if not native_extension_path.is_file():
            raise ProbeRunnerError(f"native extension does not exist: {native_extension_path}")
        if not native_extension_path.name.startswith("frostwork_native_probe."):
            raise ProbeRunnerError("native extension has an unexpected module filename")
        shutil.copy2(native_extension_path, site_packages / native_extension_path.name)
    command = build_probe_command(
        python_executable, release_root / "android.py", site_packages,
        native_extension=native_extension_path is not None,
        native_wheel=(site_packages / ".wheelhouse" / Path(native_wheel_path).name if native_wheel_path is not None else None),
        package_wheel=(site_packages / ".wheelhouse" / Path(package_wheel_path).name if package_wheel_path is not None else None),
        markupsafe_wheel=(site_packages / ".wheelhouse" / Path(markupsafe_wheel_path).name if markupsafe_wheel_path is not None else None),
        pyo3_wheel=(site_packages / ".wheelhouse" / Path(pyo3_wheel_path).name if pyo3_wheel_path is not None else None),
        bcrypt_wheel=(site_packages / ".wheelhouse" / Path(bcrypt_wheel_path).name if bcrypt_wheel_path is not None else None),
    )
    wheelhouse = site_packages / ".wheelhouse"
    selected_paths = [path for path in (native_wheel_path, package_wheel_path, markupsafe_wheel_path, pyo3_wheel_path, bcrypt_wheel_path) if path is not None]
    if selected_paths:
        wheelhouse.mkdir(parents=True, exist_ok=True)
        for selected_path in selected_paths:
            selected_path = Path(selected_path)
            if not selected_path.is_file() or selected_path.suffix != ".whl":
                raise ProbeRunnerError(f"Android package wheel does not exist or is not a wheel: {selected_path}")
            shutil.copy2(selected_path, wheelhouse / selected_path.name)
    required_markers = required_probe_markers(
        require_native_extension=native_extension_path is not None or native_wheel_path is not None,
        require_wheel_install=native_wheel_path is not None or package_wheel_path is not None or markupsafe_wheel_path is not None or bcrypt_wheel_path is not None,
        require_pyyaml=package_wheel_path is not None,
        require_markupsafe=markupsafe_wheel_path is not None,
        require_pyo3=pyo3_wheel_path is not None,
        require_bcrypt=bcrypt_wheel_path is not None,
    )
    completed = run_testbed_with_retries(
        command, cwd=release_root, required_markers=required_markers
    )
    output = completed.stdout or ""
    if completed.returncode != 0:
        raise subprocess.CalledProcessError(
            completed.returncode, command, output=output
        )
    validate_probe_output(
        output,
        require_native_extension=native_extension_path is not None or native_wheel_path is not None,
        require_wheel_install=native_wheel_path is not None or package_wheel_path is not None or markupsafe_wheel_path is not None or bcrypt_wheel_path is not None,
        require_pyyaml=package_wheel_path is not None,
        require_markupsafe=markupsafe_wheel_path is not None,
        require_pyo3=pyo3_wheel_path is not None,
        require_bcrypt=bcrypt_wheel_path is not None,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, help="Official python.org Android runtime tar.gz")
    parser.add_argument("--probe", required=True, help="Path to tools/android_build/probe_runtime.py")
    parser.add_argument("--native-extension", help="Optional ABI-tagged .so to import in the Android testbed")
    parser.add_argument("--native-wheel", help="Optional Frostwork native probe wheel to install through pip")
    parser.add_argument("--package-wheel", help="Optional upstream package wheel to install and exercise (PyYAML)")
    parser.add_argument("--markupsafe-wheel", help="Optional official PyPI MarkupSafe Android ARM64 wheel")
    parser.add_argument("--pyo3-wheel", help="Optional Frostwork PyO3/Maturin Android ARM64 wheel")
    parser.add_argument("--bcrypt-wheel", help="Optional upstream bcrypt Android ARM64 ABI3 wheel")
    args = parser.parse_args()
    if not Path(args.probe).is_file():
        parser.error(f"probe script does not exist: {args.probe}")
    if not Path(args.archive).is_file():
        parser.error(f"runtime archive does not exist: {args.archive}")
    if args.native_extension and not Path(args.native_extension).is_file():
        parser.error(f"native extension does not exist: {args.native_extension}")
    if args.native_extension and (args.native_wheel or args.package_wheel or args.markupsafe_wheel or args.pyo3_wheel or args.bcrypt_wheel):
        parser.error("--native-extension cannot be combined with wheel installation")
    if args.native_wheel and not Path(args.native_wheel).is_file():
        parser.error(f"native wheel does not exist: {args.native_wheel}")
    if args.package_wheel and not Path(args.package_wheel).is_file():
        parser.error(f"package wheel does not exist: {args.package_wheel}")
    if args.markupsafe_wheel and not Path(args.markupsafe_wheel).is_file():
        parser.error(f"MarkupSafe wheel does not exist: {args.markupsafe_wheel}")
    if args.pyo3_wheel and not Path(args.pyo3_wheel).is_file():
        parser.error(f"PyO3 wheel does not exist: {args.pyo3_wheel}")
    if args.bcrypt_wheel and not Path(args.bcrypt_wheel).is_file():
        parser.error(f"bcrypt wheel does not exist: {args.bcrypt_wheel}")
    if not os.environ.get("ANDROID_HOME"):
        parser.error("ANDROID_HOME must point to the installed Android SDK")
    with TemporaryDirectory(prefix="frostwork-android-runtime-probe-") as temp:
        run_runtime_probe(
            args.archive, args.probe, temp_dir=temp,
            native_extension_path=args.native_extension,
            native_wheel_path=args.native_wheel,
            package_wheel_path=args.package_wheel,
            markupsafe_wheel_path=args.markupsafe_wheel,
            pyo3_wheel_path=args.pyo3_wheel,
            bcrypt_wheel_path=args.bcrypt_wheel,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
