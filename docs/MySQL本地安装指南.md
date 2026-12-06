# MySQL 本地安装指南（三人各装一份）

目标：三人在各自电脑上装**同版本 MySQL、同名库 `steam`、同表结构**。
装在谁电脑上不重要，**表结构靠 `schema.sql` 同步，数据靠 `.sql` 导出同步**。

## 0. 约定

| 项 | 值 |
|---|---|
| 版本 | MySQL Community Server **8.0.44**（三人必须同版本） |
| 安装方式 | ZIP 免安装版（不写注册表、卸载=删目录） |
| 安装路径（示例） | `D:\mysql\server`，数据 `D:\mysql\data` |
| 端口 | 3306 |
| 字符集 | utf8mb4 |
| 库名 | `steam` |
| 账号 | `root` / `team`，初始密码统一 `123456`（本地开发用，不上外网） |

## 1. 下载与解压

1. 下载：<https://dev.mysql.com/get/Downloads/MySQL-8.0/mysql-8.0.44-winx64.zip>（约 234MB）
2. 解压，把里面的 `mysql-8.0.44-winx64` 整个文件夹改名为 `server`，放到 `D:\mysql\` 下
3. 目录结构应为 `D:\mysql\server\bin\mysqld.exe`

## 2. 写配置文件 `D:\mysql\my.ini`

```ini
[mysqld]
basedir=D:/mysql/server
datadir=D:/mysql/data
port=3306
character-set-server=utf8mb4
collation-server=utf8mb4_0900_ai_ci
max_connections=200
log-error=D:/mysql/log/mysql-error.log
mysqlx=0

[client]
port=3306
default-character-set=utf8mb4

[mysql]
default-character-set=utf8mb4
```

> 路径按第 1 步实际位置改。注意用正斜杠 `/`。

## 3. 初始化数据目录（只做一次）

```cmd
mkdir D:\mysql\log
D:\mysql\server\bin\mysqld --defaults-file="D:\mysql\my.ini" --initialize-insecure
```

成功标志：`D:\mysql\data` 下出现 `auto.cnf`、`#innodb_redo` 等。
此时 root 是**空密码**，下一步马上设密码。

## 4. 装成 Windows 服务（管理员）

把下面存成 `D:\mysql\install_service.bat`，**右键 → 以管理员身份运行**：

```bat
@echo off
cd /d D:\mysql
D:\mysql\server\bin\mysqld --install MySQL80 --defaults-file=D:\mysql\my.ini
net start MySQL80
pause
```

成功标志：`net start MySQL80` 显示"服务已经启动成功"，之后开机自启，不用每次手动开。

> 没有管理员权限时：用 `start_mysql.bat` 临时启动（窗口不能关），或找管理员执行一次第 4 步。
>
> ⚠️ **写 .bat 的坑**：脚本必须是 **CRLF 换行 + ASCII 内容**。用 UTF-8 + LF 保存的 bat，
> 双击会报「文件名、目录名或卷标语法不正确」——cmd 解析不了 LF 换行的括号块和中文注释。

## 5. 建库建账号

```cmd
D:\mysql\server\bin\mysql -u root --skip-password
```

```sql
ALTER USER 'root'@'localhost' IDENTIFIED BY '123456';
CREATE DATABASE steam CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'team'@'localhost' IDENTIFIED BY '123456';
GRANT ALL PRIVILEGES ON steam.* TO 'team'@'localhost';
FLUSH PRIVILEGES;
```

## 6. 验证

```cmd
D:\mysql\server\bin\mysql -u team -p123456 -e "SHOW DATABASES;"
```

能看到 `steam` 即成功。

## 7. 日常协作（重点）

1. **建表**：`git pull` 后执行一次 `mysql -u team -p123456 steam < schema.sql`
2. **拿数据**：`mysql -u team -p123456 steam < data/steam_dump.sql`
3. **导出数据**（只由负责入库的人做）：
   `mysqldump -u team -p123456 steam > data/steam_dump.sql`
4. **写冲突约定**：只有 1 人负责采集入库，其他人只读；分析结果写到自己名字后缀的表或文件

## 8. 常见坑

| 现象 | 原因 / 处理 |
|---|---|
| `3306 端口被占用` | 别的 MySQL/服务在跑，先 `netstat -ano \| findstr 3306` 查 |
| `Access denied for user` | 密码不对或用户没建，用 root 重新授权 |
| `服务安装失败` | 没以管理员运行；或已装过，先 `mysqld --remove MySQL80` |
| 中文乱码 | 建库/建表必须 utf8mb4；客户端加 `--default-character-set=utf8mb4` |
| `mysql_native_password` 报错 | 8.0 默认 caching_sha2，Python 端装 `cryptography` 或建用户时指定 `IDENTIFIED WITH mysql_native_password` |
