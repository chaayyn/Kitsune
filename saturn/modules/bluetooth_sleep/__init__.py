from saturn.module import Category, ModuleInfo

MANIFEST = ModuleInfo(
    id="bluetooth_sleep",
    name="Bluetooth en veille",
    description="Éteint le Bluetooth juste avant la mise en veille, et le rallume au réveil, seulement si c'est "
    "Saturn qui l'a éteint. Un casque ne se reconnecte plus à l'ordinateur endormi.",
    category=Category.ENERGY,
    entrypoint=".module:BluetoothSleepModule",
    default_enabled=False,
    icon="bluetooth",
)
