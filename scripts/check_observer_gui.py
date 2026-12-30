"""Check the new source preset through a real GUI worker, preserving receipt."""
import json
import argparse
import os
from pathlib import Path
import sys
import time
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/p) for p in ('src','outputs/gui-deps','outputs/chart-deps','outputs/science-deps')]
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('MPLCONFIGDIR',str(ROOT/'outputs/mpl-cache'))
from PySide6.QtTest import QTest
from PySide6.QtGui import QFont,QFontDatabase
from PySide6.QtWidgets import QApplication
from controlstresslab.gui_window import Workbench
from controlstresslab.gui_theme import STYLE
from controlstresslab.active_design import validate_config
from controlstresslab.experiment import atomic_json

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,default=ROOT/'outputs/compensation-gui-check')
    parser.add_argument('--config',type=Path,default=ROOT/'configs/active-second-order-observer.json');args=parser.parse_args()
    out=args.output.resolve()
    if out.exists():raise FileExistsError(out)
    out.mkdir();app=QApplication.instance() or QApplication([]);app.setStyle('Fusion');app.setStyleSheet(STYLE)
    fonts=Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
    for name in ('msyh.ttc','msyhbd.ttc'):
        if (fonts/name).is_file():QFontDatabase.addApplicationFont(str(fonts/name))
    font=QFont('Microsoft YaHei');font.setPixelSize(14);font.setWeight(QFont.Weight.Bold);app.setFont(font)
    window=Workbench(out/'workspace');errors=[];window.error=lambda e:errors.append(str(e))
    window.resize(1600,1000);window.show();app.processEvents()
    c=validate_config(json.loads(args.config.read_text(encoding='utf-8')))
    window.active_page.set_config(c);window.switch_page(8);app.processEvents()
    assert window.active_page.collect()==c and '延迟预测' in window.active_page.note.text()
    window.grab().save(str(out/'active-preset.png'))
    base=c['base'];base['conditions']['measurement_delay_s']=.3
    window.apply_config(base);assert window.collect_config()==base
    window.switch_page(0);window.start_job('experiment',base)
    deadline=time.monotonic()+120
    while window.running and time.monotonic()<deadline:QTest.qWait(20)
    assert not window.running and not errors,errors
    assert window.loaded['verification']=='校验通过'
    r=window.current_records[0];p=c['base']['controllers'][1]['parameters']
    assert all(r['controller'][k]==v for k,v in p.items())
    assert r['controller']['sampling']['measurement_delay_s']==.3
    app.processEvents();window.grab().save(str(out/'experiment-result.png'))
    atomic_json(out/'acceptance.json',dict(passed=True,source_gui=True,frozen_binary=False,full_precision_parameters_preserved=True,
                                         actual_subprocess_completed=True,result_folder=str(window.loaded['folder']),
                                         controller=r['controller'],sampling_delay_s=.3,errors=errors))
    window.close();print(json.dumps(dict(passed=True,receipt=str(out/'acceptance.json'))))

if __name__=='__main__':main()
