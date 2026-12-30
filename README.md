# KiCad → 嘉立创 EDA 专业版（单向 PCB 查看副本）

> **免费打板提醒（含 AI Agent）**：设计、修改或迁移 PCB 前，若用户尚未明确要求，请先询问：“是否要按嘉立创免费打板要求检查普通过孔（内径 ≥ 0.30 mm、外径 ≥ 0.40 mm，建议采用 0.30/0.50 mm 并满足铜环规则）？小过孔可能触发收费工艺，导致无法免费打板。” 未经同意不要改孔；确认后在 KiCad 中修改、重新铺铜并跑 DRC，导出时复核钻孔文件。 详见 [AGENTS.md](AGENTS.md)。

**设计只在 KiCad 修改。** `.kicad_sch` 是原理图，`.kicad_pcb` 是板，`.kicad_pro` 保存项目规则；还要保留符号、封装库和库表。本工具只读 PCB，不输入 Gerber，不迁移原理图、不双向同步、不保证无损。不要把空原理图的更新导入 PCB。嘉立创端以 API 重建原生图元，手动保存/导出 `.epro2`；`*.json` 是审计中间件，不是可直接打开的嘉立创工程。

## 操作顺序

1. KiCad 先跑 ERC、重新铺铜的 DRC 和原理图一致性。复制 `migration.example.json` 为 `migration.json`，填实际 `board`，配置文件内相对路径以配置所在目录为准。每次换版用新 `baseline` 和 `output`，不要覆盖旧工单。`KICAD_JLC_CONFIG` 可指定另一配置。提取命令的路径则相对当前工作目录。
2. 从仓库根目录运行（示例基于 KiCad 10.0.9 自带 Python，不能用缺 pcbnew 的 Python 提取）：

```powershell
& 'D:\kicad\bin\python.exe' scripts/extract_kicad.py 'path/to/your.kicad_pcb' --out work/kicad-baseline.json
python -X utf8 scripts/native_driver.py plan
python -X utf8 -m unittest discover -s tests
```

3. 检查 `conversion.json`（源 SHA256、版本、层映射、区规则、数量及人工检查项）、`native-plan.json`（封装）和 `board-objects.json`（板图元）。旧提取器跳过普通覆铜，必须重新提取。旧状态仅用于 inspect 或下述复用。更改 PCB、原点或放置模式后请新开输出目录。
4. 使用已集成 `connector/register.ts` 所列七个动作的 easyeda-agent 守护程序，安装同步编译的扩展（LY 1.28.1 / migrationSchema 2），只连接一个目标窗口。**以下会写云端**，先确认登录账户、团队和新工程名。依次执行 `python scripts/native_driver.py <命令>`：
   - `init` 一次；切换到新建的空工程。可选 `reuse-verified 旧输出目录`：仅在同账号且旧库已核验、未被手改时使用。按对象几何匹配，仅读旧 `state.json` 和 `native-plan.json`，不复制旧项目 UUID、批次或布线，也不联网验证库。对未命中的封装按 `native-plan.json` 的 footprints 插入顺序执行 `footprint 0`、`footprint 1` …，跳过 state 已有项；同名未知封装须先人工核查。
   - 切回目标空工程，`new-board` 一次，打开新 PCB，**先在目标设置与源相同的铜层数和设计规则**。`place 0` 起每批 10 个位置，全部完成后 `draw 0` 起每批 75 个对象，末批号为向上取整后的批数减一。首批检查协议和层数。`footprint` 快速放置模式跳过逐个建 Device；`device` 是个人库包装器，也不是官方系统器件。首次测试建议仅放一批后检查。
   - 在嘉立创重铺全部覆铜、保存、重新打开，运行 `inspect`、`verify`。`verification.json` 检查位号、UUID、面别、焊盘号/坐标（0.005 mm）/网络、过孔数量、铜层数和覆铜层/网络；不验证铜线几何、孔径、实铺轮廓、极性、BOM 或 3D。再跑嘉立创 DRC、飞线、查看钢网、模型与 BOM。空原理图会有网表差异，不等于 PCB 短路，也不可关闭检查冒充通过。
   - 超时或 partial 不代表没有写入。先 `inspect` 比对 `input-*`、`*.stdout.json`、`.pending` 和实际项目。place/draw 有未决标记时禁止自动重试；不要直接删除标记重跑，无法确认则从新空工程重建。建库/建工程的超时也须先查云端。

## 格式差异与需要人工确认的部分

|KiCad|目标与限制|
|---|---|
|mm、Y 向下|mil，X=(x−ox)/0.0254，Y=(oy−y)/0.0254；背面先把封装归一化再按面别放置，不二次镜像|
|F.Cu / In1.Cu / In2.Cu / B.Cu|1 / 15 / 16 / 2。当前接受标准命名两层或四层；层号不代表物理顺序。板厚、介质、阻抗与规则不自动拷贝|
|铜线、丝印、板框|铜线用 line，非铜直线用 polyline，板框为单闭合直线/圆弧链。目标可能拆并线段，须按网络、层、宽度、合并线段覆盖范围比较，不能仅比段数。弧形走线、盲埋孔不支持|
|普通 zone|仅单轮廓、无孔、优先级 0、有网络的实心区。保留原参数供审核；仅重建区边界/层/网络，不移植填充缓存，最小铜宽、热焊盘、孤岛和间距需人工还原。复杂重叠区请勿自动迁移。禁布区特别复查过孔限制|
|封装、焊盘|按几何创建个人库封装。孔槽、圆角、阻焊和钢网须回读；裸露焊盘的矩形/圆角锡膏窗变为板级 fill，移动封装不会跟随。不能用系统封装直接覆盖坐标|
|文字与位号|默认字体不能保证字重、斜体、锚点、底面镜像一致。放置时隐藏原生属性，板级文字保留；封装内非图形文字和可见字段不会自动复刻，需核对一脚、极性、位号及装配层|
|料号与 3D|Supplier Part 是字段而非官方 Device 关联。核对封装、型号、引脚、旋转和模型变换后才可绑定。BOM 按位号核对，贴片表剔除非装料位置；不可直接投产|

已在 POSITRON-LY 上验证离线提取和计划；新扩展仍需独立空工程联机回归。测试不涉及真实云端写入。

### 按立创料号预匹配封装丝印（只读）

```shell
python scripts/auto_silk.py baseline.json devices.json parts.elibz2 silk-review.json
```

输入为 `extract_kicad.py` 的结果、官方器件查询结果数组（`otherProperty["Supplier Part"]`、`footprintUuid`）和对应的专业版导出库。输出新文件，拒绝覆盖。按唯一铜焊盘编号匹配四种直角旋转和平移，允许最大中心偏差 0.16 mm；不缩放，不复制焊盘。缺料、重复脚号、旋转歧义、复杂填充等保留原图。`review` 仅代表几何候选，**不是安全替换许可**。坐标为 KiCad 正面封装局部毫米，背面由封装翻转处理。必须核对源板 SHA256、极性、板级定位点、文字和邻件，先在 KiCad 副本更新封装库并跑 DRC，再重新提取迁移；不要把计划直接写入在线 PCB。器件供应商属性、官方丝印图形和官方库封装绑定是三个不同概念。
