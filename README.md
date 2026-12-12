# AutoShop Gen · 汇川 PLC 离线工程生成

[下载 v1.0.0 工具包](https://github.com/taozhejun/autoshop-gen/releases/download/v1.0.0/autoshop-gen.zip) · [全部版本](https://github.com/taozhejun/autoshop-gen/releases) · [MIT](LICENSE)

## 支持版本与验证范围

| 项目 | 版本与范围 |
| --- | --- |
| 原厂软件 | 随包 H6UA8 模板和新建工程的历史记录标注 **AutoShop V4.10.0.0**。开发机安装的是 **V4.12.0.3**。 |
| PLC 机型 | H6UA8 已通过随包示例验证。H5U、Easy 系列需要匹配的机型模板。 |
| 运行环境 | Windows，建议 Python 3.12 及以上，已用 3.14 测试。可选原厂编译还需本机 AutoShop 和 .NET Framework 32 位 C# 编译器。 |

三个示例均通过离线生成和静态检查。工程版本标记和本机安装版本均不能证明原厂编译兼容性，本次发布未在上述两个版本中逐一实编。

根据 JSON 需求生成 AutoShop 工程目录，可定义变量、组织梯形图、检查程序并按需调用本机编译器。随包提供 H6UA8 空工程模板和三个可复现的示例。

## 第一次运行

在 Windows 安装 Python 3.12 或更新版本，完整解压 ZIP，在包含 `spec_build.py` 的目录打开 PowerShell。离线生成和静态检查使用 Python 标准库。

```powershell
python -X utf8 spec_build.py 需求/示例需求.json --out build/SPECDEMO
python -X utf8 compile_check.py build/SPECDEMO --strict
python -X utf8 project.py build/SPECDEMO
```

打开 `build/SPECDEMO/SPECDEMO.hcp` 查看结果。工程依赖同目录的梯形图、变量表和配置文件，移交时请复制整个目录。

## 从示例改成自己的工程

复制 [示例需求](需求/示例需求.json)，用 `name` 设置工程名，在 `vars` 中声明变量名、类型和注释。按示例修改引用这些变量的程序段。指令参数可查 [BLK 引脚表](BLK指令引脚表.md)。

| 需求 | 命令 |
| --- | --- |
| 二维数组 | `python -X utf8 spec_build.py 需求/需求_二维数组.json --out build/array` |
| 结构体 | `python -X utf8 spec_build.py 需求/需求_结构体.json --out build/struct` |
| 查看模板、机型与增量选项 | `python -X utf8 spec_build.py --help` |

其他机型请先在 AutoShop 中保存匹配机型的空工程，通过 `--template` 传入其目录。基于已有工程修改时用 `--base` 指定工程副本，用 `--out` 指定新目录。重复运行优先更换输出目录，`--rebuild` 会重建目标目录。

## 可选的原厂编译

需要本机安装 AutoShop 和 .NET Framework 的 32 位 C# 编译器。先在编辑器中关闭目标工程，将示例路径改为本机安装目录。首次执行会从随包的 C# 源码构建辅助程序。

```powershell
$env:AUTOSHOP_DIR = 'D:\Inovance Control\AutoShop'
python -X utf8 autoshop_compile.py build/SPECDEMO --json
```

静态检查和原厂编译分别运行。发布前验证覆盖三个示例的离线生成与静态检查，未做现场 PLC 验证。

## MCP 接入

支持 stdio 的客户端可将命令设为 Python 解释器的绝对路径，参数依次为 `-X`、`utf8` 和 `mcp_server.py` 的绝对路径。将工作目录设为解压目录。直接运行服务会等待客户端输入。连接前请确认工具有权读写的工程目录。


## 许可

本项目自有代码采用 [MIT 许可证](LICENSE)。第三方组件和商标归各自权利人所有。使用原厂开发环境需自行安装并取得授权。
