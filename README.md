# 鼓罐录包

所属领域：系统与存储  
子方向：畸形字节流对抗编解码 · 车队 CAN FD 录包

把车队总线上的灵活数据率帧收进正式录包册。长度码必须和载荷字节数一致，速率切换位不能中途改口，错误被动与脱离总线的帧进废帧匣，扩展标识要先在电控登记册里。同一序号的重传只加次数，不覆盖原先的载荷和时刻。册页与册脊同一事务落库。负载板按占用时间上色，越过门槛显示越阈。

骨架：一帧要么整笔写入正式册并留下册脊，要么整笔落入废帧匣。后续若要改写入方式，只能在整笔册脊同事务与影子册页升正之间择一，不能混用。

## 匣册分家与清零灯

废帧匣的记录来源在落库时定死（`scrap_bin.source`）：`scrap` 是废帧，`folio` 是混进来的正式页（串页），`isolated` 是转入隔离待拆的记录。列表、基线、清零灯和切口旁观都读同一份来源计数，页面不各算一套。

本次口径锁定为甲，不再改口：

- 匣册一混读，清零指示灯立即熄灭；不把混读算作清零成功。
- 正式录包册与废帧匣分列可读。正式册只碰 `log_folio`，匣子列表只出 `source='scrap'`，串页和隔离各走 `/api/scrap/mixed`、`/api/scrap/isolated`。
- 正式侧零增混入：投影、隔离、拆清都不改正式册页数；拆清时原册页还在就只删投影。
- 一键清匣只受理纯废帧；匣里有任何非废帧就整笔拒绝，既不清废帧，也不碰正式页。
- 乙路径的隔离待拆是旁路：串页转隔离后清零灯保持熄灭，拆清前不判清零成功；拆清后才按匣内实况重新点灯。

接口：`GET /api/scrap`（真废帧）、`GET /api/scrap/state`（灯与三面基线）、`GET /api/scrap/mixed`、`GET /api/scrap/isolated`、`POST /api/scrap/probe`（复现台架样本 DC-SCRAP-15）、`POST /api/scrap/clear`、`POST /api/scrap/isolate`、`POST /api/scrap/resolve`。

## 一键起

```bash
docker compose up -d --build
```

浏览器打开 http://127.0.0.1:15325 ，工号 `can01`，口令 `can01`。

库文件由环境变量 `DRUMCAN_DB` 指定，默认 `data/drumcan.sqlite`。容器里挂在 `/data/drumcan.sqlite`。

## 本机调试

```bash
pip install -r requirements.txt
set PYTHONPATH=backend
set DRUMCAN_DB=data/drumcan.sqlite
uvicorn drumcan.main:app --host 0.0.0.0 --port 15311
pytest
python scripts/count_loc.py
```

## 页面

登录、CAN 帧投喂、帧解码预览、正式录包册、废帧匣、总线负载板。

## 技术栈

FastAPI、Vue 3、SQLite。单服务容器，端口 15311。
