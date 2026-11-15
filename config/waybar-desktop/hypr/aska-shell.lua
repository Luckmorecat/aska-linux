-- Aska Waybar desktop. This file belongs to you after first login.
hl.on("hyprland.start", function()
    hl.exec_cmd("waybar")
    hl.exec_cmd("mako")
    hl.exec_cmd("hypridle")
    hl.exec_cmd("systemctl --user daemon-reload && systemctl --user start aska-polkit-agent.service")
end)
hl.bind("SUPER + D", hl.dsp.exec_cmd("fuzzel"))
hl.bind("SUPER + L", hl.dsp.exec_cmd("hyprlock"))
