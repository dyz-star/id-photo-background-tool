# 证件照换底工具

Windows 本地离线小工具，给纯色背景证件照换白、蓝、红底或自定义颜色。使用传统颜色分割和边缘处理，保留原照片五官，无需联网、无账号、无上传、无水印。

## 下载与使用

在本仓库 Releases 中下载 `IDPhotoBackground-Windows-x64.zip`，完整解压后双击 `IDPhotoBackground.exe`。Windows 64 位版本自带运行环境，无需另外安装 Python。

1. 打开照片，程序自动识别原底色。
2. 选择白底、蓝底、红底或自定义背景颜色。
3. 识别不准确时，选“取底色”并点击照片背景；用换底范围、发丝边缘、局部修补画笔调整。
4. 选择 JPG、PNG 或 WebP 格式。
5. 选择常用尺寸，或自定义毫米 / 像素尺寸与 DPI。
6. 选择居中裁切或完整保留（留边），设置文件大小上限并导出。

左侧选项可以滚动，导出按钮始终显示在下方。预览中的蓝框表示居中裁切的范围，可勾选“查看原图”对比。

## 尺寸与文件大小

| 预设 | 毫米 | 300 DPI 输出像素 |
| --- | --- | --- |
| 一寸 | 25 × 35 | 295 × 413 |
| 二寸 | 35 × 49 | 413 × 579 |
| 小一寸 | 22 × 32 | 260 × 378 |
| 小二寸 | 33 × 48 | 390 × 567 |

毫米与像素按 `像素 = 毫米 ÷ 25.4 × DPI` 换算并取整。预设采用[常见冲印尺寸](https://www.idphoto.cn/guige.html?page=1)，各提交系统的要求可能不同，可直接自定义像素。

- 支持 1 MB、500 KB、200 KB、自定义 KB，或不限文件大小。
- 上限使用十进制：1 MB 表示严格小于 1,000,000 字节。
- JPG / WebP 在限制内自动选取压缩质量。
- 选择一寸、二寸或自定义尺寸后，始终保留指定的精确像素尺寸；无法同时满足大小限制时明确提示。
- “原比例 / 自动尺寸”模式下，必要时可缩小像素以满足文件大小限制。
- PNG 使用无损保存；超过限制时提示改用 JPG / WebP、减小尺寸或放宽限制，不会自动降色或更改指定尺寸。
- JPG / PNG 写入打印 DPI；WebP 写入 EXIF 分辨率信息，打印软件对 WebP 的支持可能不同。

## 适用范围

适合背景颜色比较均匀的证件照，包括有适度明暗渐变的蓝底、红底。复杂背景、人物与背景同色、白衣服配白底可能需要局部修补。工具不做人脸重建或美颜，也不自动判断某项证件对构图、服装、面部占比的要求。

打开照片时自动应用 EXIF 方向。程序阻止直接覆盖当前原图，输出文件不会复制原图的 GPS、设备信息等 EXIF 字段。

## 从源码运行

需要 Python 3.10+，推荐在虚拟环境中安装依赖：

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe photo_tool.pyw
```

运行测试：

```powershell
python -m unittest -v test_photo_core.py
python photo_tool.pyw --self-check gui-check.json
```

打包 Windows EXE：

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name IDPhotoBackground --icon app.ico photo_tool.pyw
```

首次启动单文件 EXE 需要解压自带运行环境，可能耗时几秒。

## 隐私与许可证

照片处理代码无网络调用。个人照片不属于本仓库内容。

项目代码使用 MIT License。Pillow、NumPy、Python、Tcl/Tk 等运行库保留各自许可证；发布包附有第三方许可证。
