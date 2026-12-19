' DeckPad Studio PC 브릿지 — 창 없이 백그라운드 실행
' 사용법: 이 파일을 더블클릭하면 gene_deck_server.py 가 콘솔 창 없이 켜집니다.
'         끄려면 작업관리자에서 pythonw.exe 종료, 또는 stop-deck.vbs 실행.
Option Explicit
Dim fso, sh, dir, py, tries, i
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
sh.CurrentDirectory = dir

' pythonw.exe 위치를 PATH → py 런처 순서로 찾는다
py = ""
For i = 0 To 0
  If sh.Run("cmd /c where pythonw >nul 2>nul", 0, True) = 0 Then py = "pythonw"
Next
If py = "" Then
  If sh.Run("cmd /c where pyw >nul 2>nul", 0, True) = 0 Then py = "pyw"
End If
If py = "" Then
  ' 설치 경로 직접 탐색 (python.org 설치 기본 위치)
  Dim paths, p
  paths = Array( _
    sh.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python313\pythonw.exe"), _
    sh.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python312\pythonw.exe"), _
    sh.ExpandEnvironmentStrings("%LOCALAPPDATA%\Programs\Python\Python314\pythonw.exe"), _
    "C:\Python313\pythonw.exe", "C:\Python312\pythonw.exe")
  For Each p In paths
    If fso.FileExists(p) Then py = """" & p & """"
  Next
End If
If py = "" Then
  MsgBox "pythonw.exe 를 찾지 못했습니다. Python 설치를 확인해 주세요.", 48, "DeckPad Studio"
  WScript.Quit 1
End If

sh.Run py & " """ & dir & "\gene_deck_server.py""", 0, False
