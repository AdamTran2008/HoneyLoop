#Requires AutoHotkey v2.0
#SingleInstance Force
SendMode "Event"
SetKeyDelay 30, 30

; ================= SETTINGS =================
StepMs         := 700   ; how long each move in the farming pattern lasts (ms)
FarmMinutes    := 0     ; minutes to farm before going home to convert (0 = farm forever)
ConvertSeconds := 60    ; how long to stand at the hive converting
RespawnMs      := 8000  ; wait after reset for your character to respawn

; Path from your hive to your field after a reset. Each entry is [key, milliseconds].
; Walk it yourself once and time it. Example: [["w", 4000], ["d", 2500]]
; Only used when FarmMinutes > 0.
HivePathToField := []

; Movement pattern inside the field (a square, so you end where you started)
Pattern := ["w", "d", "s", "a"]
; ============================================

running := false

F1::StartMacro()
F2::StopMacro()
F3::ExitApp()

StartMacro() {
    global running
    if running
        return
    if !WinExist("ahk_exe RobloxPlayerBeta.exe") {
        MsgBox "Roblox isn't open."
        return
    }
    WinActivate "ahk_exe RobloxPlayerBeta.exe"
    running := true
    ToolTip "Bee macro running  (F2 stop, F3 quit)", 10, 10
    farmStart := A_TickCount

    while running {
        Click "Down"                         ; hold to swing your collector
        for key in Pattern {
            if !running
                break
            HoldKey(key, StepMs)
        }
        Click "Up"

        if running && FarmMinutes > 0 && (A_TickCount - farmStart) > FarmMinutes * 60000 {
            GoConvert()
            farmStart := A_TickCount
        }
    }
    ReleaseAll()
    ToolTip
}

StopMacro() {
    global running
    running := false
    ReleaseAll()
    ToolTip "Bee macro stopped (F1 start, F3 quit)", 10, 10
    SetTimer () => ToolTip(), -2000
}

GoConvert() {
    ; Reset character -> spawns at hive
    Send "{Esc}"
    Wait(600)
    Send "r"
    Wait(600)
    Send "{Enter}"
    Wait(RespawnMs)
    if !running
        return
    Send "e"                                ; start converting pollen
    Wait(ConvertSeconds * 1000)
    for step in HivePathToField {           ; walk back to the field
        if !running
            return
        HoldKey(step[1], step[2])
    }
}

HoldKey(key, ms) {
    Send "{" key " down}"
    Wait(ms)
    Send "{" key " up}"
}

; Sleep that stops early when you press F2
Wait(ms) {
    end := A_TickCount + ms
    while running && A_TickCount < end
        Sleep 50
}

ReleaseAll() {
    for k in ["w", "a", "s", "d"]
        Send "{" k " up}"
    Click "Up"
}
