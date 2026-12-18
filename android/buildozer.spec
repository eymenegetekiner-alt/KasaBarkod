[app]
title = KasaBarkod
package.name = kasabarkod
package.domain = org.eymen
source.dir = .
source.include_exts = py,png,jpg,kv,json
version = 1.0
requirements = python3,kivy,pillow,pyzbar,libzbar,libiconv,android,openssl,certifi
orientation = landscape
fullscreen = 0
android.permissions = CAMERA,INTERNET
android.features = android.hardware.camera
android.api = 33
android.minapi = 24
android.archs = arm64-v8a
p4a.branch = master
p4a.local_recipes = ./recipes
android.accept_sdk_license = True
android.allow_backup = True

[buildozer]
log_level = 2
warn_on_root = 0
