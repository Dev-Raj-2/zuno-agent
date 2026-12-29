# Renders assets/demo.gif. Needs https://github.com/charmbracelet/vhs, Zuno installed
# (pip install -e .) and the fake Jira running: python3 demo/fake_jira.py &
# Then: vhs demo/zuno.tape
Output assets/demo.gif
Set Shell "bash"
Set FontSize 15
Set Width 1100
Set Height 720
Set Padding 18
Set Theme "Catppuccin Mocha"
Set TypingSpeed 40ms

Hide
Type "export ZUNO_DEMO=$(mktemp -d) && python3 demo/demo.py setup $ZUNO_DEMO >/dev/null && clear"
Enter
Show
Type "python3 demo/demo.py replay $ZUNO_DEMO"
Sleep 300ms
Hide
Enter
Show
Sleep 16s
