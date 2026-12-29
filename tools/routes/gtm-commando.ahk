; From nm_Bugrun in Natro Macro v1.1.2 (GPL-3.0): Commando Chick's hideout, on foot.
nm_gotoramp()
nm_Walk(44.75, BackKey, LeftKey)
nm_Walk(42.5, LeftKey)
nm_Walk(8.5, BackKey)
nm_Walk(22.5, LeftKey)
send "{" RotLeft " 2}"
nm_Walk(27, FwdKey)
nm_Walk(12, LeftKey, FwdKey)
nm_Walk(11, FwdKey)
nm_Walk(10, LeftKey)
HyperSleep(50)
nm_Walk(6, RightKey)
HyperSleep(50)
nm_Walk(2, LeftKey)
HyperSleep(50)
nm_Walk(7, FwdKey)
HyperSleep(750)
send "{" SC_Space " down}"
HyperSleep(50)
send "{" SC_Space " up}"
nm_Walk(5.5, FwdKey)
HyperSleep(750)
Loop 3
{
	send "{" SC_Space " down}"
	HyperSleep(50)
	send "{" SC_Space " up}"
	nm_Walk(6, FwdKey)
	HyperSleep(750)
}
nm_Walk(1, FwdKey)
send "{" SC_Space " down}"
HyperSleep(50)
send "{" SC_Space " up}"
nm_Walk(6, FwdKey)
HyperSleep(750)
nm_Walk(5, FwdKey)
