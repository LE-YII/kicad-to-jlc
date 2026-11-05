# kicad迁移至嘉立创

这种东西小范围享受就可以了。

这次采用的是**读取 KiCad 坐标，再通过连接器批量重绘嘉立创原生 PCB 对象**：封装、焊盘、器件、走线、过孔和板框。不是鼠标一个个画，也不是直接改 Gerber。

## 记住这几条

- **不迁移铺铜**：原铺铜区域、填充铜岛、45° 网格铜形全部跳过。在嘉立创里按板框重新建立原生动态铺铜；已经手工修好的铺铜，补料号时别再碰。
- **几何和选料分开**：先保留位置、旋转、正反面、焊盘、脚号和网络，再匹配立创料号、厂商型号及 3D。核对电气参数、封装尺寸和脚序，不要见到同名封装就直接替换。
- **补料号不等于换成库器件**：这次保留原封装，只补供应商字段、库器件 UUID 和模型关联。没有直接替换原生 Device 引用；需要真正替换时，另核对焊盘映射。
- **查库慢一点**：一次一个请求，前一个结束后至少等 6 秒，成功结果缓存复用；失败就停，别并发重试。这个间隔是本次经验，不代表官方限额。
- **模型不能只看“已关联”**：尺寸、旋转、镜像和高度仍要在 3D 里检查。丝印可单独补外轮廓，避开焊盘开窗。
- **最终看保存重开后的结果**：核对图层、坐标、逐脚网络、规则和钻孔，再跑 DRC。孔径或走线调整后，保留铺铜定义并重新计算填充。PCB 单独迁移时，不要错误绑定空白原理图；也别放宽规则来消错。

## 附的脚本

| 文件 | 用处 |
| --- | --- |
| `scripts/extract_kicad.py` | 用 KiCad 自带 Python 提取几何，直接跳过普通铺铜 |
| `scripts/native_driver.py` | 生成参数，分批建立封装、放器件、画板框和布线 |
| `connector/migration-redraw.ts` | 本次连接器的原生重绘核心，含项目校验和回读 |
| `scripts/catalog_serial.py` | 查库串行、6 秒间隔、成功缓存和进程互斥 |
| `scripts/bind_metadata.py` | 按已核实的匹配表补料号和 3D，检查几何及铺铜没变化 |

脚本从本次工程整理，已移除本机路径、工程 ID 和缓存；**是参考源码，不是通用一键转换器**。基于 [easyeda-agent](https://github.com/zhoushoujianwork/easyeda-agent)；先将 `connector/` 的动作接入其 handler 和 action 注册表，再构建匹配版本的连接器/daemon。接入条目见 [register.ts](connector/register.ts)。这不包含原理图迁移。

复制 `migration.example.json` 为 `migration.json`，填写 CLI 路径、坐标原点及输出目录；在能 `import pcbnew` 的 Python 环境运行：

```powershell
python scripts/extract_kicad.py your-board.kicad_pcb --out work/kicad-baseline.json
python scripts/native_driver.py plan
python scripts/native_driver.py draw-plan
```

重绘阶段按 `init → 打开新工程 → footprint N → new-board → place N → draw N` 分批执行，`N` 从 0 开始；先设置目标铜层数，切回目标 PCB 后再放置、布线。中断先回读已创建内容，不要直接重跑。布线用带网络的原生 POLY；坐标为 mil、Y 向上，内层 ID 以实际叠层为准。特殊焊盘、禁布区、网络类和差分规则需要逐项适配。

料号补关联示例见 [bindings.example.json](examples/bindings.example.json)。`bind_metadata.py` 默认只生成计划，确认匹配后用 `--apply` 写入；写后保存，重载后再用 `--verify` 核对。匹配不确定的留空，不乱绑。
