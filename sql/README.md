# MySQL 建库与用库手册

对应 README 第四节表结构、第五节协作流程。所有命令在 **PowerShell** 下验证过。

---

## 0. 一次性准备

### 0.1 把 mysql 命令加进 PATH（可选但强烈建议）

每条命令都写全路径 `"C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe"` 很啰嗦。加进 PATH：

```powershell
# 当前会话临时生效
$env:Path += ";C:\Program Files\MySQL\MySQL Server 8.4\bin"

# 永久生效（用户级，不用管理员）
[Environment]::SetEnvironmentVariable(
  "Path",
  [Environment]::GetEnvironmentVariable("Path", "User") + ";C:\Program Files\MySQL\MySQL Server 8.4\bin",
  "User")
```

改完**关掉所有 PowerShell 窗口重开**，`Path` 才生效。验证：`mysql --version`。

### 0.2 配置 login-path，免每天输密码

密码明文写在脚本里有泄露风险（尤其要提交 Git）。MySQL 官方的做法是把它存进 `%APPDATA%\MySQL\.mylogin.cnf`：

```powershell
mysql_config_editor set --login-path=steam --host=127.0.0.1 --port=3306 --user=root --password
```

会提示 `Enter password:`，输入 root 密码。之后所有命令用 `--login-path=steam` 代替 `-u root -p`：

```powershell
mysql --login-path=steam -e "SELECT 1;"
```

查看已存了哪些（不显示密码）：

```powershell
mysql_config_editor print --all
mysql_config_editor remove --login-path=steam    # 删除
```

> 这个文件是**混淆**不是强加密。本机个人用可以，不要把它拷贝给别人。

---

## 1. 建库

### 1.1 顺序：先建表结构，再灌种子数据

```powershell
cd C:\Users\Alexander\Desktop\python学期设计\pythonBigHomework\sql

# 建库 + 7 张表 + 1 个视图
mysql --login-path=steam --default-character-set=utf8mb4 -e "source schema.sql"

# 6 品类 + 246 游戏 + 300 条品类关系
mysql --login-path=steam --default-character-set=utf8mb4 -e "source seed_dim.sql"
```

两个参数缺一不可：

| 参数 | 不加会怎样 |
|---|---|
| `--login-path=steam` | 每条命令都要交互输密码，没法写进脚本 |
| `--default-character-set=utf8mb4` | 中文按 GBK 解释，报 `Incorrect string value`，或存进去变成乱码 |

### 1.2 关于重定向 `<` 的坑

网上教程都写 `mysql -u root -p < schema.sql`。**在 PowerShell 里这条会直接报错**：

```
运算符“<”是为将来使用而保留的。
```

三种正确写法，按推荐顺序：

```powershell
# 方式一：mysql 内置 source 命令（最省事，跨平台）
mysql --login-path=steam --default-character-set=utf8mb4 -e "source schema.sql"

# 方式二：走 cmd，让 cmd 做字节级重定向（不会经过 PowerShell 的编码转换）
cmd /c "mysql --login-path=steam --default-character-set=utf8mb4 < schema.sql"

# 方式三：Get-Content 管道（会有编码转换风险，不推荐处理中文 SQL）
Get-Content -Raw schema.sql | mysql --login-path=steam --default-character-set=utf8mb4
```

### 1.3 也可以手动一行建库

```sql
CREATE DATABASE IF NOT EXISTS steam
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;
```

`utf8mb4` 不是可有可无：MySQL 的 `utf8` 是**假的 UTF-8**（最多 3 字节），存不了 emoji。Steam 评论里 emoji 很多，用 `utf8` 会直接插入失败。

> `CREATE DATABASE` 和 `CREATE SCHEMA` 在 MySQL 里**完全等价**，只是两个名字。

---

## 2. 用库：进入与查看

```powershell
mysql --login-path=steam           # 进入交互式终端
```

进了 `mysql>` 提示符之后：

```sql
USE steam;                          -- 切库；之后再执行 SQL 就不用写库名
SHOW DATABASES;                     -- 列出所有库
SHOW TABLES;                        -- 当前库所有表
SHOW TABLES FROM steam;             -- 不切换也能看
DESC dim_game;                      -- 看表结构（等价 DESCRIBE / EXPLAIN）
SHOW CREATE TABLE clean_game_metric\G   -- 看建表语句（含外键、CHECK、注释）\G 竖排输出
SHOW CREATE VIEW v_category_metric\G
SHOW INDEX FROM bridge_game_category;
```

`\G` 是小技巧：把宽表结果竖着排，不用横向拖滚动条。结尾**不要加分号**。

### 2.1 退出

```sql
EXIT;    -- 或 QUIT;  或 Ctrl+D
```

### 2.2 不进入终端直接执行（脚本里最常用）

```powershell
# 单条
mysql --login-path=steam -e "SELECT COUNT(*) FROM steam.dim_game;"

# 多条用分号隔开
mysql --login-path=steam -e "USE steam; SELECT * FROM dim_category;"

# 结果导出成 CSV（做报告很好用）
mysql --login-path=steam --default-character-set=utf8mb4 `
  -e "SELECT * FROM steam.v_category_metric" > out.csv
```

---

## 3. 常用查询（对着本项目写）

```sql
-- 六个品类各有多少游戏（应该每类 50）
SELECT c.category_name, COUNT(*) AS games
FROM bridge_game_category b
JOIN dim_category c ON c.category_id = b.category_id
GROUP BY c.category_name
ORDER BY c.sort_order;

-- 一个游戏属于哪些品类（多对多的典型用途）
SELECT g.game_name, c.category_name, b.top_rank
FROM dim_game g
JOIN bridge_game_category b ON b.app_id = g.app_id
JOIN dim_category c ON c.category_id = b.category_id
WHERE g.app_id = 35140;

-- 各品类 Top10
SELECT c.category_name, b.top_rank, g.game_name
FROM bridge_game_category b
JOIN dim_game g ON g.app_id = b.app_id
JOIN dim_category c ON c.category_id = b.category_id
WHERE b.top_rank <= 10
ORDER BY c.sort_order, b.top_rank;

-- 品类平均好评率（数据导进 clean 层之后才有结果）
SELECT c.category_name, COUNT(*) AS n, ROUND(AVG(m.positive_rate), 2) AS avg_rate
FROM clean_game_metric m
JOIN bridge_game_category b ON b.app_id = m.app_id
JOIN dim_category c ON c.category_id = b.category_id
WHERE m.rule_version = 'v1'
GROUP BY c.category_name
ORDER BY avg_rate DESC;
```

### 3.1 元数据查询：不用记，问 `information_schema`

```sql
-- 我库里有哪些表、各多少行（近似值）
SELECT table_name, table_rows
FROM information_schema.tables
WHERE table_schema = 'steam';

-- 某张表有哪些列、什么类型、能否为空
SELECT column_name, column_type, is_nullable, column_default, column_comment
FROM information_schema.columns
WHERE table_schema = 'steam' AND table_name = 'snapshot_game_metric'
ORDER BY ordinal_position;

-- 库的字符集对不对
SELECT default_character_set_name, default_collation_name
FROM information_schema.schemata WHERE schema_name = 'steam';
```

---

## 4. 导入数据：两种方式

### 4.1 Python + pandas（推荐，团队都在用）

```python
import pandas as pd
from sqlalchemy import create_engine

engine = create_engine(
    "mysql+pymysql://root:你的密码@127.0.0.1:3306/steam?charset=utf8mb4",
    pool_pre_ping=True,
)

df = pd.read_csv("data/reviews.csv", encoding="utf-8-sig")   # 注意 BOM
df["voted_up"] = df["voted_up"].map({"True": 1, "False": 0})
df.to_sql("reviews", engine, if_exists="append", index=False, chunksize=500)
```

两个坑：`utf-8-sig`（文件带 BOM，用 `utf-8` 第一列名会变成 `\ufeffurl`）；`to_sql` 默认 `if_exists='fail'`，表已存在会报错。

### 4.2 LOAD DATA LOCAL INFILE（快，但要开开关）

```sql
LOAD DATA LOCAL INFILE 'C:/path/to/reviews.csv'
INTO TABLE reviews
CHARACTER SET utf8mb4
FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '"'
LINES TERMINATED BY '\n'
IGNORE 1 LINES;
```

前提：服务端 `local_infile=ON`（8.4 默认 OFF），客户端也要加 `--local-infile=1`。

```sql
SHOW VARIABLES LIKE 'local_infile';
SET GLOBAL local_infile = 1;   -- 需要管理员权限，重启后失效
```

路径用**正斜杠** `/`，反斜杠在 SQL 字符串里是转义符。

---

## 5. 备份与恢复

```powershell
# 备份整个库（含表结构 + 数据）
mysqldump --login-path=steam --default-character-set=utf8mb4 `
  --single-transaction --routines --triggers steam > steam_backup.sql

# 只备份表结构（提交给队友时用这个，仓库里不放数据）
mysqldump --login-path=steam --no-data steam > schema_only.sql

# 恢复
mysql --login-path=steam --default-character-set=utf8mb4 -e "source steam_backup.sql"
```

`--single-transaction` 让备份期间不锁表，InnoDB 下必加。

**Git 仓库约定**：`schema.sql` 和 `seed_dim.sql` 提交，`steam_backup.sql` 不提交（数据会变、体积大、含业务数据）。加到 `.gitignore`：

```
*.sql.bak
steam_backup.sql
.env
```

---

## 6. 账号与权限

```sql
-- 建一个只读账号给负责分析的人
CREATE USER 'steam_ro'@'localhost' IDENTIFIED BY '只读密码';
GRANT SELECT ON steam.* TO 'steam_ro'@'localhost';
FLUSH PRIVILEGES;

-- 看某账号有什么权限
SHOW GRANTS FOR 'steam_ro'@'localhost';

-- 收回
REVOKE SELECT ON steam.* FROM 'steam_ro'@'localhost';
DROP USER 'steam_ro'@'localhost';
```

---

## 7. 报错对照表

| 报错 | 原因 | 处理 |
|---|---|---|
| `ERROR 2003 (10061)` | 服务没跑 | `Get-Service MySQL84`；`Start-Service MySQL84` |
| `ERROR 1045 Access denied` | 密码错 / login-path 没配 | 重跑 `mysql_config_editor set` |
| `ERROR 1049 Unknown database 'steam'` | 建库脚本没执行 | 跑 `schema.sql` |
| `ERROR 1146 Table doesn't exist` | 没 `USE steam` 或建表脚本失败 | 加库名前缀 `steam.dim_game` |
| `Incorrect string value: '\xF0\x9F...'` | emoji 撞上 utf8（3 字节） | 库/表/连接三处都要 `utf8mb4` |
| `Data too long for column` | 评论超长 | `review` 用 `TEXT`/`MEDIUMTEXT`，别用 `VARCHAR(255)` |
| `Cannot add or update a child row` | 外键找不到父行 | 先插 `dim_game`，再插 `bridge`/`snapshot` |
| `Duplicate entry` | 唯一键冲突 | 用 `INSERT IGNORE` 或 `ON DUPLICATE KEY UPDATE` |
| 中文存进去变问号 | 连接字符集 | 命令加 `--default-character-set=utf8mb4` |
| PowerShell 报 `<` 保留 | 重定向不支持 | 用 `-e "source x.sql"` 或 `cmd /c` |

---

## 8. 本库结构速查

| 表 | 层 | 关键字段 | 谁负责写 |
|---|---|---|---|
| `raw_collection_batch` | 原始 | `batch_id`、`source_type`、`status` | 采集（丁奕铭） |
| `raw_game_record` | 原始 | `batch_id`、`app_id`、`raw_json` | 采集（丁奕铭） |
| `dim_game` | 维度 | `app_id` PK、`game_name` | 种子 + 详情采集 |
| `dim_category` | 维度 | `category_id`、`category_name` | 种子 |
| `bridge_game_category` | 维度 | `(app_id, category_id)` PK、`top_rank` | 种子 |
| `snapshot_game_metric` | 快照 | `(app_id, captured_at)` 唯一、`price`、`online_players` | 采集（丁奕铭） |
| `clean_game_metric` | 清洗 | `source_snapshot_id`、`positive_rate`、`rule_version` | 清洗（聂峰） |
| `analysis_summary` | 缓存 | `metric_key`、`payload` | 查询服务层 |
| `v_category_metric` | 视图 | 上面几张表的宽表 | 只读 |

全项目统一口径：**好评率 0–100**（`positive_rate DECIMAL(5,2)`，`92.50` 表示 92.5%）。
