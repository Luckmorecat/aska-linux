-- Aska minimal Hyprland. This file belongs to you after first login.
hl.on("hyprland.start", function()
    hl.exec_cmd("xdg-user-dirs-update")
    hl.exec_cmd("hypridle")
    hl.exec_cmd("systemctl --user daemon-reload && systemctl --user start aska-polkit-agent.service")
end)
hl.bind("SUPER + L", hl.dsp.exec_cmd("hyprlock"))
