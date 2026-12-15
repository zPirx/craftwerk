"""A responsive container classifies once its first show has laid it out, with no resize after the show."""


def test_first_show_reclassifies(qapp):
    from PySide6.QtWidgets import QPushButton, QVBoxLayout, QWidget
    from qtflex.responsive_container import ResponsiveContainer

    outer = QWidget()
    lay = QVBoxLayout(outer)
    c = ResponsiveContainer()
    c.add(QPushButton("a fairly long button label " * 3))
    widths = []
    c.width_changed.connect(widths.append)
    lay.addWidget(c)
    outer.resize(200, 60)
    outer.show()
    at_show = len(widths)
    for _ in range(5):
        qapp.processEvents()
    assert len(widths) == at_show + 1 and widths[-1] == c.width()
    assert c.width_class == "min"
    outer.close()
