"""Build PyYAML's upstream PEP 517 source distribution for Android ARM64."""
from __future__ import annotations
import argparse, base64, csv, hashlib, io, json, os, re, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
from .audit_native_elf import ElfAuditError, audit_native_elf
from .build_native_probe import NativeBuildError, _dependency_closure, _run_readelf
from .source_artifacts import safe_extract_source_tarball
from .pep517_android import AndroidPep517EnvironmentError, create_android_pep517_environment
from .pep517_runner import Pep517WheelBuildError, build_isolated_pep517_wheel

PYYAML_VERSION = "6.0.4"
PYYAML_SHA256 = "e24bf71af8a432d7808fabff134d38dfe16d3cbb41f2873bb4b1e42422de0a1a"
LIBYAML_VERSION = "0.2.6"
LIBYAML_SHA256 = "d872e14e3439245919bc0ec2793182e89b4dc6dcc156ef7db47fe3510dee8bc7"
SOURCES = ("api.c", "reader.c", "scanner.c", "parser.c", "loader.c", "writer.c", "emitter.c", "dumper.c")

def _run(command, env=None):
    print("FROSTWORK_COMMAND=" + repr(command))
    subprocess.run(command, check=True, env=env, text=True)

def build_libyaml(source, prefix, clang, llvm_ar, api):
    source, prefix = Path(source), Path(prefix)
    include, src = source / "include", source / "src"
    if not (include / "yaml.h").is_file() or any(not (src / n).is_file() for n in SOURCES):
        raise NativeBuildError("LibYAML source tree is incomplete")
    work = prefix.parent / "libyaml-build"
    work.mkdir(parents=True, exist_ok=True)
    target = f"--target=aarch64-linux-android{api}"
    defines = ["-DYAML_VERSION_MAJOR=0", "-DYAML_VERSION_MINOR=2",
               "-DYAML_VERSION_PATCH=6", '-DYAML_VERSION_STRING="0.2.6"']
    objects = []
    for name in SOURCES:
        obj = work / (name[:-2] + ".o")
        _run([str(clang), target, "-O2", "-fPIC", "-I" + str(include),
              "-I" + str(src), *defines, "-c", str(src / name), "-o", str(obj)])
        objects.append(str(obj))
    libdir, incdir = prefix / "lib", prefix / "include"
    libdir.mkdir(parents=True, exist_ok=True); incdir.mkdir(parents=True, exist_ok=True)
    archive = libdir / "libyaml.a"
    _run([str(llvm_ar), "rcs", str(archive), *objects])
    shutil.copy2(include / "yaml.h", incdir / "yaml.h")
    return archive

def _hash(data):
    return "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()

def _record(files, record):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    for name, data in sorted(files.items()):
        if name == record:
            continue
        writer.writerow((name, _hash(data), str(len(data))))
    writer.writerow((record, "", ""))
    return out.getvalue().encode()

def retag_wheel(wheel, python_minor, api):
    wheel = Path(wheel)
    cp = "cp" + python_minor.replace(".", "")
    platform = f"android_{api}_arm64_v8a"
    expected = f"pyyaml-{PYYAML_VERSION}-{cp}-{cp}-{platform}.whl"
    suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    with zipfile.ZipFile(wheel) as src:
        names = src.namelist()
        if len(names) != len(set(names)):
            raise NativeBuildError("upstream wheel has duplicate ZIP paths")
        extensions = [n for n in names if n.startswith("yaml/_yaml.") and n.endswith(".so")]
        if len(extensions) != 1:
            raise NativeBuildError(f"expected one PyYAML extension, found {extensions}")
        old = extensions[0]; new = "yaml/_yaml" + suffix
        files = {}
        for name in names:
            data = src.read(name)
            if name == old: name = new
            if name.endswith(".dist-info/WHEEL"):
                data = re.sub(rb"(?m)^Tag: .+$", f"Tag: {cp}-{cp}-{platform}".encode(), data)
            files[name] = data
    record = f"pyyaml-{PYYAML_VERSION}.dist-info/RECORD"
    if record not in files or f"pyyaml-{PYYAML_VERSION}.dist-info/WHEEL" not in files:
        raise NativeBuildError("wheel lacks WHEEL or RECORD")
    files[record] = _record(files, record)
    dest = wheel.with_name(expected)
    temp = dest.with_suffix(".whl.tmp")
    with zipfile.ZipFile(temp, "w") as out:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980,1,1,0,0,0))
            info.compress_type = zipfile.ZIP_DEFLATED; info.external_attr = 0o100644 << 16
            out.writestr(info, data)
    temp.replace(dest)
    return dest, new

def _patch_pyyaml_setup_py(setup_py):
    """Force PyYAML's custom build_ext to use only target headers and libraries."""
    setup_py = Path(setup_py)
    setup_text = setup_py.read_text(encoding="utf-8")
    build_method = "    def build_extensions(self):\n        self.check_extensions_list(self.extensions)\n"
    target_build_method = (
        "    def build_extensions(self):\n"
        "        import shlex\n"
        "        cc = shlex.split(os.environ['FROSTWORK_ANDROID_CC'])\n"
        "        linker = shlex.split(os.environ['FROSTWORK_ANDROID_LINKER'])\n"
        "        target_includes = os.environ['FROSTWORK_ANDROID_INCLUDE_DIRS'].split(os.pathsep)\n"
        "        target_libraries = os.environ['FROSTWORK_ANDROID_LIBRARY_DIRS'].split(os.pathsep)\n"
        "        self.include_dirs = list(target_includes)\n"
        "        self.library_dirs = list(target_libraries)\n"
        "        self.rpath = []\n"
        "        self.compiler.include_dirs = list(target_includes)\n"
        "        self.compiler.library_dirs = list(target_libraries)\n"
        "        self.compiler.runtime_library_dirs = []\n"
        "        self.compiler.set_executable('compiler', cc)\n"
        "        self.compiler.set_executable('compiler_so', cc + ['-fPIC'])\n"
        "        self.compiler.set_executable('linker_so', linker)\n"
        "        for ext in self.extensions:\n"
        "            ext.include_dirs = list(target_includes)\n"
        "            ext.library_dirs = list(target_libraries)\n"
        "            ext.runtime_library_dirs = []\n"
        "        self.check_extensions_list(self.extensions)\n"
    )
    if setup_text.count(build_method) != 1:
        raise NativeBuildError("PyYAML setup.py build_ext patch anchor changed; refusing an unsafe patch")
    setup_py.write_text(setup_text.replace(build_method, target_build_method), encoding="utf-8")


def build_pyyaml(*, prefix, ndk, python_minor, api, pyyaml_archive, libyaml_archive, output_dir):
    if not re.fullmatch(r"3\.(14|15)", python_minor):
        raise NativeBuildError("only CPython 3.14/3.15 are enabled")
    if api != 29:
        raise NativeBuildError("initial Android target is API 29")
    prefix, ndk = Path(prefix).resolve(), Path(ndk).resolve()
    suffix = f".cpython-{python_minor.replace('.', '')}-aarch64-linux-android.so"
    try:
        toolchain = create_android_pep517_environment(
            prefix=prefix,
            ndk=ndk,
            python_minor=python_minor,
            api=api,
            extension_suffix=suffix,
        )
    except AndroidPep517EnvironmentError as exc:
        raise NativeBuildError(str(exc)) from exc

    prebuilt = toolchain.sysroot.parent
    clang, readelf = toolchain.clang, toolchain.readelf
    libpython = toolchain.libpython
    ar = prebuilt / "bin" / "llvm-ar"
    if not ar.is_file():
        # A host ar is a safe fallback for the generic archive container;
        # it does not inspect or rewrite the ARM64 ELF members.
        host_ar = shutil.which("ar")
        ar = Path(host_ar) if host_ar else ar
    required = (ar, Path(pyyaml_archive), Path(libyaml_archive))
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise NativeBuildError("required PyYAML Android build inputs are missing: " + ", ".join(missing))
    output_dir = Path(output_dir); output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="frostwork-pyyaml-") as tmp:
        root = Path(tmp); ly, py = root/"libyaml", root/"pyyaml"
        from .source_artifacts import safe_extract_source_tarball
        safe_extract_source_tarball(libyaml_archive, ly); safe_extract_source_tarball(pyyaml_archive, py)
        lr = [p for p in ly.iterdir() if p.is_dir() and (p/"src/api.c").is_file()]
        pr = [p for p in py.iterdir() if p.is_dir() and (p/"pyproject.toml").is_file()]
        if len(lr)!=1 or len(pr)!=1: raise NativeBuildError("unexpected upstream sdist layout")
        build_libyaml(lr[0], prefix, clang, ar, api)
        # PyYAML has a custom build_ext class. Patch only its compiler command
        # selection so host sysconfig cannot leak an x86_64 compiler/linker.
        setup_py = pr[0] / "setup.py"
        setup_text = setup_py.read_text(encoding="utf-8")
        _patch_pyyaml_setup_py(setup_py)
        cp = "cp" + python_minor.replace(".", "")
        soname = "_yaml" + suffix
        target = f"--target=aarch64-linux-android{api}"
        env = dict(toolchain.environment)
        env.update({
            "CC": f"{clang} {target}",
            "FROSTWORK_ANDROID_CC": f"{clang} {target}",
            "FROSTWORK_ANDROID_LINKER": f"{clang} {target} -shared -Wl,--no-undefined -Wl,-z,max-page-size=16384 -Wl,-soname,{soname}",
            "FROSTWORK_ANDROID_INCLUDE_DIRS": os.pathsep.join((str(prefix/"include"/f"python{python_minor}"), str(prefix/"include"))),
            "FROSTWORK_ANDROID_LIBRARY_DIRS": str(prefix/"lib"),
            "CFLAGS": "-fPIC -O2",
            "CPPFLAGS": f"-I{prefix/'include'/f'python{python_minor}'} -I{prefix/'include'}",
            "LDSHARED": f"{clang} {target} -shared -Wl,--no-undefined -Wl,-z,max-page-size=16384 -Wl,-soname,{soname}",
            "LDFLAGS": "", "LD_RUN_PATH": "", "PYYAML_FORCE_LIBYAML": "1",
            "PYYAML_FORCE_CYTHON": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "PIP_NO_CACHE_DIR": "1"
        })
        for key in ("CPATH","C_INCLUDE_PATH","CPLUS_INCLUDE_PATH","LIBRARY_PATH"): env.pop(key,None)
        config = {"include_dirs":[str(prefix/"include"/f"python{python_minor}"), str(prefix/"include")],
                  "library_dirs":[str(prefix/"lib")],
                  "libraries":[f"python{python_minor}"]}
        raw = root/"wheels"
        try:
            upstream_wheel = build_isolated_pep517_wheel(
                project=pr[0],
                wheelhouse=raw,
                environment=env,
                pip_args=(
                    "--config-settings",
                    "pyyaml_build_config=" + json.dumps(config, separators=(",", ":")),
                ),
            )
        except Pep517WheelBuildError as exc:
            raise NativeBuildError(str(exc)) from exc
        if not upstream_wheel.name.startswith("pyyaml-6.0.4-"):
            raise NativeBuildError(f"unexpected PyYAML wheel: {upstream_wheel.name}")
        wheel, extension = retag_wheel(upstream_wheel,python_minor,api)
        with zipfile.ZipFile(wheel) as z: data=z.read(extension)
        elf=root/Path(extension).name; elf.write_bytes(data)
        dynamic=_run_readelf(readelf,"-d","-W",target=elf)
        symbols=_run_readelf(readelf,"--dyn-syms","-W",target=elf)
        needed=re.findall(r"\(NEEDED\).*?Shared library: \[([^\]]+)\]",dynamic)
        deps=_dependency_closure(readelf=readelf,libpython=libpython,lib_dir=prefix/"lib",
            ndk_sysroot=prebuilt/"sysroot",api=api,initial_needed=needed)
        try:
            report=audit_native_elf(elf_data=data,dynamic=dynamic,dynamic_symbols=symbols,
                filename=Path(extension).name,expected_libpython=f"libpython{python_minor}.so",
                declared_android_api=api,dependency_symbol_tables=deps,minimum_load_alignment=16384)
        except (ValueError,ElfAuditError) as exc: raise NativeBuildError(str(exc)) from exc
        report.update({"package":"PyYAML","version":PYYAML_VERSION,"build_backend":"_pyyaml_pep517 (PEP 517 isolated)",
            "native_dependency":"LibYAML 0.2.6 static","wheel":wheel.name})
        print("FROSTWORK_PYYAML_ANDROID_WHEEL="+json.dumps(report,sort_keys=True))
        dest=output_dir/wheel.name; shutil.copy2(wheel,dest)
    print(f"FROSTWORK_PYYAML_WHEEL_PATH={dest}")
    return dest

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--prefix",required=True); p.add_argument("--ndk",required=True)
    p.add_argument("--python-minor",required=True,choices=("3.14","3.15"))
    p.add_argument("--api",type=int,default=29); p.add_argument("--pyyaml-archive",required=True)
    p.add_argument("--libyaml-archive",required=True); p.add_argument("--output-dir",required=True)
    a=p.parse_args()
    build_pyyaml(prefix=a.prefix,ndk=a.ndk,python_minor=a.python_minor,api=a.api,
        pyyaml_archive=a.pyyaml_archive,libyaml_archive=a.libyaml_archive,output_dir=a.output_dir)
    return 0
if __name__=="__main__": raise SystemExit(main())
