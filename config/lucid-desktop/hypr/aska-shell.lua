-- Aska Lucid desktop. Lucid owns the bar, notifications, launcher and locker.
hl.on("hyprland.start", function()
    hl.exec_cmd("xdg-user-dirs-update")
    hl.exec_cmd("awww-daemon")
    hl.exec_cmd("systemctl --user daemon-reload && systemctl --user start aska-lucid.service")
end)
hl.bind("SUPER + D", hl.dsp.exec_cmd("qs ipc call launcher toggle"))
hl.bind("SUPER + E", hl.dsp.exec_cmd('"$HOME/.config/quickshell/lucidlumen/lumen"'))
hl.bind("SUPER + L", hl.dsp.exec_cmd("qs ipc call lock lock"))
