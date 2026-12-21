' Krea студия: включает Krea (ComfyUI + ящик), если выключена, и открывает окно студии.
' Окно сразу показывает «Включаю Krea…» и само переходит в студию, когда она готова.
Set fso = CreateObject("Scripting.FileSystemObject")
here = fso.GetParentFolderName(WScript.ScriptFullName)
root = fso.GetParentFolderName(here)
Set sh = CreateObject("WScript.Shell")
sh.Run "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File """ & root & "\krea-engine.ps1"" -Quiet -Owner studio", 0, False
page = "file:///" & Replace(here & "\start.html", "\", "/")
sh.Run "msedge --app=""" & page & """ --window-size=1500,950", 1, False
