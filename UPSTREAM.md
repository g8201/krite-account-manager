# TcNo Account Switcher

Steam account switching and removal in this release were reimplemented in Python after inspecting TCNOco/TcNo-Acc-Switcher at commit f29543d6ec98a4015cf6d0845cadd50c8fc0c22c.

https://github.com/TCNOco/TcNo-Acc-Switcher

Inspected files include internal/steam/loginusers.go, internal/steam/switcher.go, internal/steam/service.go, and internal/steam/accounts_list.go. The relevant operations read Steam loginusers.vdf, change MostRecent/AutoLogin/RememberPassword flags, set the Windows AutoLoginUser registry value, restart Steam, and remove individual saved account rows.

This is an integration of the Steam features into the krite interface. It does not embed the Go/Wails application, import its private account store, or include other platform integrations. The new account history belongs to krite and contains account names and Steam IDs, not passwords or raw tokens.

The application source for this release is distributed under GNU GPL version 3. See LICENSE. Embedded third-party Python/runtime components retain their respective licenses.
