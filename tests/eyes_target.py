import sys,os,json
from pathlib import Path
sys.path.insert(0,os.path.expandvars(r'%LOCALAPPDATA%\FreefallTerra\qt'))
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt
out=Path(sys.argv[1]);log=[]
app=QApplication([]);w=QWidget();w.setWindowTitle('Forkdive Eyes Test');w.resize(1700,950)
l=QGridLayout(w)
for i,(name,color) in enumerate([('Kırmızı','#d33'),('Yeşil','#3a3'),('Mavi','#36d')]):
    b=QPushButton(name);b.setMinimumHeight(120);b.setStyleSheet(f'background:{color};color:white;font:20pt')
    b.clicked.connect(lambda _=0,n=name:(log.append(n),out.write_text(json.dumps(log,ensure_ascii=False),'utf8')));l.addWidget(b,0,i)
s=QSlider(Qt.Horizontal);s.setRange(0,100);s.valueChanged.connect(lambda v:out.with_suffix('.slider').write_text(str(v)));l.addWidget(QLabel('Ses seviyesi'),1,0);l.addWidget(s,1,1,1,2)
w.show();w.raise_();w.activateWindow();app.exec()
