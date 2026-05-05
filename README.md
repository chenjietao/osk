# KDE Plasma 虚拟屏幕键盘

这是一个为 KDE Plasma / Wayland 场景编写的轻量虚拟屏幕键盘。它的目标很直接：让屏幕触控或远程触控时，仍然可以把按键发送给当前活动窗口，而不是把焦点抢到键盘自身。

## 开发背景

我在局域网里使用 `Sunshine + Moonlight` 串流电脑到手机。手机端的鼠标控制可以直接依赖触屏完成，但文字输入很不方便，因为远程场景下通常不会接实体键盘。

KDE Plasma 6.3 自带的虚拟键盘在我的使用环境里不可用，所以我单独写了这个小工具，用来补齐远程控制时最关键的输入能力。

## 实现原理

这个项目由三部分组成：

- `osk.py`
  基于 `GTK 3` 绘制一个可点击的键盘界面。
- `uinput`
  通过 Linux 内核的 `uinput` 设备注入按键事件，让目标应用把输入当成真实键盘事件处理。
- `kwinrulesrc`
  配合 KWin 窗口规则，把虚拟键盘窗口设为置顶、并禁止它抢占输入焦点。这样点击虚拟键盘按钮时，输入仍然会发往当前正在操作的目标窗口。

如果没有 KWin 规则，屏幕键盘作为普通窗口被点击后，焦点很容易切换到键盘本身，结果就是“能点键盘，但打不到目标程序里”。这也是这里专门配套窗口规则的原因。

## 文件说明

- `osk.py`：虚拟键盘主程序
- `osk.desktop`：桌面启动器模板，安装时会自动替换为当前用户的实际路径
- `kwinrulesrc`：KWin 规则样例
- `install.sh`：安装脚本，可重复执行，不会重复追加同一条 KWin 规则

## 安装

安装脚本会完成以下操作：

1. 把 `osk.py` 复制到 `~/.local/bin/`
2. 把 `osk.desktop` 复制到 `~/.local/share/applications/`
3. 把 KWin 规则写入 `~/.config/kwinrulesrc`
   - 如果文件不存在，直接复制
   - 如果文件已存在，只追加缺失的规则
   - 如果规则已经存在，不重复添加

执行：

```bash
chmod +x install.sh
./install.sh
```

如果 KWin 没有立即应用新规则，重新登录 KDE Plasma 一次即可。

## 运行方式

安装完成后，可以：

- 在应用启动器里搜索“虚拟键盘”
- 或者直接运行：

```bash
~/.local/bin/osk.py --theme dark
~/.local/bin/osk.py --theme light
~/.local/bin/osk.py --theme system
```

## 依赖说明

这个仓库当前只提供文件安装，不负责自动安装依赖。运行 `osk.py` 需要至少具备：

- `python3`
- `GTK 3` 的 Python 绑定（`gi` / `PyGObject`）
- `python-evdev`
- 系统允许当前用户访问 `/dev/uinput`

不同发行版上的包名可能不同，需要按自己的系统环境安装。
