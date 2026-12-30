"""Native active-testing workspace: explicit protocol, large saved charts and raw traces."""
from copy import deepcopy
import json
from pathlib import Path
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QWidget,QVBoxLayout,QHBoxLayout,QComboBox,QLineEdit,QTableWidget,
    QTableWidgetItem,QHeaderView,QFileDialog)
from matplotlib.figure import Figure
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
from .active_design import default_config, validate_config, LABELS
from .active_plots import draw
from .gui_analysis import action,text
from .gui_components import StageHeader,Foldout
from .gui_theme import PLOT,style_plot


class ActivePage(QWidget):
    def __init__(self,window):
        super().__init__();self.window=window;self.loaded=None;self.config=default_config()
        layout=QVBoxLayout(self);layout.addWidget(StageHeader("09","主动抗扰测试","RESEARCH PILOT / 固定控制器 · 多约束搜索 · 同预算对照"))
        self.editor=QWidget();bar=QHBoxLayout(self.editor)
        bar.addWidget(action("使用当前实验",self.from_current));bar.addWidget(action("导入测试协议",self.import_config))
        bar.addWidget(action("编辑范围与方法",self.edit_config));bar.addWidget(action("另存协议",self.save_config))
        self.budget=QLineEdit("24");self.budget.setMaximumWidth(65)
        self.seeds=QLineEdit("1101,1102,1103");self.seeds.setMaximumWidth(170)
        bar.addWidget(text("每方法预算",True));bar.addWidget(self.budget);bar.addWidget(text("重复种子",True));bar.addWidget(self.seeds)
        self.start_button=action("开始主动测试",self.start);self.start_button.setProperty("primary",True);bar.addWidget(self.start_button)
        layout.addWidget(self.editor)
        self.note=text("开发预实验：全程固定PID。初始工况计入预算；独立检查不参与决策。",True);self.note.setWordWrap(True);layout.addWidget(self.note)
        tools=QHBoxLayout();self.mode=QComboBox()
        for key,label in (("discovery","失败类型发现曲线"),("coverage","约束类别覆盖"),("violations","违反要求次数"),("map","搜索工况分布"),("trajectory","选中工况轨迹")):self.mode.addItem(label,key)
        tools.addWidget(self.mode);self.case=QComboBox();self.case.setMinimumWidth(220);tools.addWidget(self.case,1)
        tools.addWidget(action("打开原始数据",self.open_trace));tools.addWidget(action("独立复现此工况",self.use_case));layout.addLayout(tools)
        self.figure=Figure(facecolor=PLOT,layout="constrained");self.canvas=FigureCanvasQTAgg(self.figure);self.canvas.setMinimumHeight(330);layout.addWidget(self.canvas,1)
        self.table=QTableWidget(0,7);self.table.setHorizontalHeaderLabels(["种子","方法","评价数","首次违反","失败类型","约束类别","运行失败"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.drawer=Foldout("方法对照与消融 / 完整依据见报告",self.table,height=220);layout.addWidget(self.drawer)
        self.mode.currentIndexChanged.connect(self.redraw);self.case.currentIndexChanged.connect(self.redraw)
        self.budget.textChanged.connect(self.dirty);self.seeds.textChanged.connect(self.dirty)
    def dirty(self):
        if self.loaded:self.note.setText("测试协议草稿已修改；当前图表仍来自上一次冻结结果。")
    def set_config(self,c):
        self.config=deepcopy(c);self.budget.setText(str(c["budget"]));self.seeds.setText(",".join(map(str,c["seeds"])))
        count=len(c["seeds"])*(len(c["methods"])*c["budget"]+c["holdout_size"])
        params=next(x["parameters"] for x in c["base"]["controllers"] if x["name"]==c["controller"])
        method="双自由度PID" if params.get("derivative_reference_weight",0.) else c["controller"]
        if "dob_bandwidth" in params: method="延迟预测＋扰动观测PID"
        elif "lead_time_s" in params: method="超前滞后PID"
        self.note.setText(f"草稿：{c['base']['model']} / {method} · {len(c['axes'])}维范围 · 合计{count}次闭环评价；范围/阈值见编辑协议。")
    def collect(self):
        c=deepcopy(self.config);c.update(budget=int(self.budget.text()),seeds=[int(x.strip()) for x in self.seeds.text().split(",")])
        return validate_config(c)
    def from_current(self):
        try:self.set_config(default_config(self.window.collect_config()))
        except Exception as exc:self.window.error(exc)
    def import_config(self):
        name,_=QFileDialog.getOpenFileName(self,"导入主动测试协议","","JSON (*.json)")
        if name:
            try:self.set_config(validate_config(json.loads(Path(name).read_text(encoding="utf-8-sig"))))
            except Exception as exc:self.window.error(exc)
    def edit_config(self):
        from PySide6.QtWidgets import QDialog,QDialogButtonBox,QFormLayout,QCheckBox,QDoubleSpinBox,QSpinBox,QGridLayout
        from .robustness import allowed_axes
        try:c=self.collect()
        except Exception as exc:self.window.error(exc);return
        dialog=QDialog(self);dialog.setWindowTitle("主动测试：工况范围、要求与对照方法");dialog.resize(850,700)
        layout=QVBoxLayout(dialog)
        layout.addWidget(text("控制器参数保持当前协议中的值；调整实验配置后，可用“使用当前实验”重新建立协议。",True))
        axes={**allowed_axes(c["base"]["model"]),"disturbance.start_s":"扰动开始时刻 / s","disturbance.pulse_width_s":"脉冲持续时间 / s"}
        grid=QGridLayout();layout.addLayout(grid);axis_boxes=[]
        for col,title in enumerate(("启用","工况轴","下限","上限")):grid.addWidget(text(title,True),0,col)
        def real(value):
            box=QDoubleSpinBox();box.setRange(-1e8,1e8);box.setDecimals(8);box.setValue(value);box.setKeyboardTracking(False);return box
        for row in range(6):
            a=c["axes"][row] if row<len(c["axes"]) else dict(key="conditions.noise_std",low=0.,high=.02)
            enabled=QCheckBox();enabled.setChecked(row<len(c["axes"]));choice=QComboBox()
            for key,label in axes.items():choice.addItem(label,key)
            choice.setCurrentIndex(choice.findData(a["key"]));low=real(a["low"]);high=real(a["high"])
            for col,widget in enumerate((enabled,choice,low,high)):grid.addWidget(widget,row+1,col)
            axis_boxes.append((enabled,choice,low,high))
        limits=QHBoxLayout();layout.addLayout(limits);threshold_boxes={}
        for key,label in (("error_max","归一化误差上限"),("saturation_max","饱和比例上限"),("variation_max","动作变化率上限 / s⁻¹")):
            enabled=QCheckBox(label);enabled.setChecked(c["thresholds"][key] is not None);box=real(c["thresholds"][key] or 0.)
            box.setMinimum(0.);box.setMaximum(1. if key=="saturation_max" else 1e8)
            limits.addWidget(enabled);limits.addWidget(box);threshold_boxes[key]=(enabled,box)
        methods=QGridLayout();layout.addLayout(methods);method_boxes={}
        for i,(key,label) in enumerate(LABELS.items()):
            box=QCheckBox(label);box.setChecked(key in c["methods"]);methods.addWidget(box,i//2,i%2);method_boxes[key]=box
        form=QFormLayout();layout.addLayout(form);numbers={}
        for key,label,low,high in (("pool_size","候选工况池大小",8,256),("initial","共同初始工况（计入预算）",2,32),
            ("holdout_size","每个重复的独立检查数",1,64),("exploration_every","每几次补充一次全域探索",2,20)):
            box=QSpinBox();box.setRange(low,high);box.setValue(c[key]);form.addRow(label,box);numbers[key]=box
        radius=real(c["novelty_radius"]);radius.setRange(.000001,1.);form.addRow("重复失败区域半径（标准化坐标）",radius)
        layout.addWidget(text("时序范围须对齐采样周期；所有方法、初始化和独立检查均计入总预算。",True))
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel);layout.addWidget(buttons)
        def accept():
            try:
                value=deepcopy(c);value["axes"]=[dict(key=choice.currentData(),low=low.value(),high=high.value()) for enabled,choice,low,high in axis_boxes if enabled.isChecked()]
                value["thresholds"]={key:box.value() if enabled.isChecked() else None for key,(enabled,box) in threshold_boxes.items()}
                value["methods"]=[key for key,box in method_boxes.items() if box.isChecked()]
                value.update({key:box.value() for key,box in numbers.items()});value["novelty_radius"]=radius.value()
                self.set_config(validate_config(value));dialog.accept()
            except Exception as exc:self.window.error(exc)
        buttons.accepted.connect(accept);buttons.rejected.connect(dialog.reject);dialog.exec()
    def save_config(self):
        try:
            c=self.collect();name,_=QFileDialog.getSaveFileName(self,"另存测试协议","active-config.json","JSON (*.json)")
            if name:Path(name).write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding="utf8")
        except Exception as exc:self.window.error(exc)
    def start(self):
        if self.window.running:return
        try:self.window.start_job("active",self.collect())
        except Exception as exc:self.window.error(exc)
    def set_busy(self,active):self.editor.setEnabled(not active)
    def load_saved(self,loaded):
        self.loaded=loaded;self.records=loaded["records"];self.summary=json.loads((loaded["folder"]/"summary.json").read_text(encoding="utf8"))
        self.set_config(loaded["manifest"]["config"]);self.case.blockSignals(True);self.case.clear()
        for r in self.records:self.case.addItem(r["case_id"]+" / "+r["requirement"],r["case_id"])
        self.case.blockSignals(False);self.table.setRowCount(len(self.summary["groups"]))
        for row,g in enumerate(self.summary["groups"]):
            values=(g["seed"],LABELS[g["method"]],g["evaluations"],g["first_violation_at"] if g["first_violation_at"] is not None else "预算内未找到",g["failure_types"],len(g["constraints_found"]),g["run_failures"])
            for col,x in enumerate(values):self.table.setItem(row,col,QTableWidgetItem(str(x)))
        self.note.setText("冻结预实验 · "+loaded["verification"]+f" · {len(self.records)}次评价 · 描述性失败分桶，效果以对照为准，搜索失败比例不是运行风险。")
        self.redraw()
    def selected(self):
        return next((r for r in getattr(self,"records",[]) if r["case_id"]==self.case.currentData()),None)
    def redraw(self):
        if not self.loaded:return
        draw(self.figure,self.loaded["folder"],self.summary,self.records,self.loaded["manifest"]["config"],self.mode.currentData(),self.selected())
        style_plot(self.figure);self.canvas.draw_idle()
    def open_trace(self):
        r=self.selected()
        if r:QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.loaded["folder"]/r["trace_file"])))
    def use_case(self):
        if self.window.running:return
        r=self.selected()
        if r:
            try:
                from .experiment import load_result
                if load_result(self.loaded["folder"])["verification"]!="校验通过":raise ValueError("来源校验不通过，不能作为完整工况复现")
                # Preserve all sampled axis precision; the ordinary six-decimal form cannot represent it.
                self.window.start_job("experiment",deepcopy(r["run_config"]))
            except Exception as exc:self.window.error(exc)
