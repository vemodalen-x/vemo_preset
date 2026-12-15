# 第三方组件与分发

- VemoBridge.lrplugin/json.lua 来自 [rxi/json.lua v0.1.2](https://github.com/rxi/json.lua/tree/v0.1.2)，源码中保留 MIT 许可和作者声明。
- Qt for Python / PySide6 Essentials、Shiboken 与 Qt 运行库按适用的 LGPL、GPL 或商业许可使用。目录式构建方便保留共享库。对外分发前必须按实际模块核对许可，附版权与许可证文本，落实替换动态库、对应源代码提供等义务，必要时使用商业许可。
- rawpy 为 MIT，LibRaw 有 LGPL/CDDL 等许可选项，需按实际构建核查编解码组件。当前 Linux 验证环境的 rawpy.flags 报告 GPL2 与 GPL3 去马赛克包均未开启。Windows 发行物需单独核查。OpenCV 及其 wheel 内第三方库、Pillow、NumPy、tifffile、ExifRead、Python、网络和安装依赖依各自许可。
- PyInstaller 使用带引导程序例外的许可。构建脚本收集当前环境的依赖清单和可找到的许可证副本，其中包括测试工具。此清单不能代替对最终发行物中实际捆绑库的审查。仓库不附 Adobe、付费精修插件或平台 SDK 二进制。Adobe 产品和网络服务需用户具备相应权限。
- 竖屏短片使用本机独立安装的 FFmpeg，编码为 H.264。源码和 Windows 构建流程不附带 FFmpeg 命令行程序。请核对自己使用的版本、libx264 等组件的许可和编码格式在使用地区的要求。
- 示例项目用本仓库代码生成插画。开发时单独获取的 RAW 测试样本不包含在源码、示例或安装目录内。测试来源及许可见验证报告。请勿将未经授权的摄影样本用于商业推广。
