src = open('/mnt/f/Proto/android/app/src/main/java/app/rdpi/TunnelService.kt').read()

# notification() gains optional text override
src = src.replace('''    private fun notification(status: TunnelState): Notification {''',
'''    private fun notification(status: TunnelState, text: String = status.label): Notification {''')
src = src.replace('.setContentTitle("R-DPI").setContentText(status.label)',
                  '.setContentTitle("R-DPI").setContentText(text)')

# meter uses it instead of duplicating the builder
old = '''            val text = TunnelState.UP.label + speedText(now, prev)
            val stop = PendingIntent.getService(
                this, 1, Intent(this, TunnelService::class.java).setAction(STOP),
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            )
            val n = Notification.Builder(this, CHANNEL)
                .setContentTitle("R-DPI").setContentText(text)
                .setSmallIcon(R.drawable.ic_tunnel).setOngoing(true).setOnlyAlertOnce(true)
                .setContentIntent(openApp())
                .addAction(Notification.Action.Builder(null, "Отключить", stop).build())
                .build()
            getSystemService(NotificationManager::class.java).notify(NOTIFICATION, n)'''
new = '''            val text = TunnelState.UP.label + speedText(now, prev)
            getSystemService(NotificationManager::class.java)
                .notify(NOTIFICATION, notification(TunnelState.UP, text))'''
assert old in src
src = src.replace(old, new)
open('/mnt/f/Proto/android/app/src/main/java/app/rdpi/TunnelService.kt','w').write(src)
print('dedup ok')
