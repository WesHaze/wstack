"""Create and audit a diagnostic 3MF copy for slicers rejecting open surface labels."""
import argparse
from pathlib import Path
import sys
import zipfile

sys.dont_write_bytecode = True
from check_assembly import audit


def create(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(source) as a:
        if a.namelist().count('3D/3dmodel.model') != 1:
            raise ValueError('Expected single-model 3MF')
        with zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED) as b:
            for item in a.namelist():
                data = a.read(item)
                if item == '3D/3dmodel.model':
                    data = data.replace(b'type="surface"', b'type="model"')
                b.writestr(item, data)
    return audit(source, destination)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Original assembly')
    parser.add_argument('destination', type=Path, help='New diagnostic 3MF file')
    args = parser.parse_args()
    create(args.source, args.destination)
