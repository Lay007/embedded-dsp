"""Save build identity and source hashes without local paths or device serials."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[3]
    firmware = root / "experiments/000_bringup/exp000_bringup"
    paths = [firmware / "CMakeLists.txt", firmware / "CMakePresets.json",
             firmware / "stm32f767xi_flash.ld"]
    for folder in ("Src", "Inc", "cmake"):
        paths.extend(p for p in (firmware / folder).rglob("*") if p.is_file())
    image = args.build / "evidence.bin"
    subprocess.run(["arm-none-eabi-objcopy", "-O", "binary",
                    str(args.build / "exp000_bringup.elf"), str(image)], check=True)
    result = dict(
        git_head=subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        working_tree_dirty=bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=root)),
        flash_sha256=sha(image),
        flash_bytes=image.stat().st_size,
        compiler=subprocess.check_output(["arm-none-eabi-gcc", "--version"], text=True).splitlines()[0],
        cmake=subprocess.check_output(["cmake", "--version"], text=True).splitlines()[0],
        ninja=subprocess.check_output(["ninja", "--version"], text=True).strip(),
        source_sha256={str(p.relative_to(root)).replace("\\", "/"): sha(p) for p in sorted(paths)},
    )
    cache = (args.build / "CMakeCache.txt").read_text(encoding="utf-8")
    result["configuration"] = {
        key: next(line.split("=", 1)[1] for line in cache.splitlines() if line.startswith(key + ":"))
        for key in ("EXP000_CLOCK_MHZ", "EXP000_PWM_MODE", "EXP000_MCO2", "CMAKE_BUILD_TYPE")
    }
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
