"""Iconos vectoriales dibujados en código (sin archivos externos)."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

_cache = {}


def icon(name, color="#e8ebf5", size=64):
    key = (name, color, size)
    if key in _cache:
        return _cache[key]
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    s = size / 24.0
    p.scale(s, s)
    c = QColor(color)
    pen = QPen(c, 2.0, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    _draw(p, name, c)
    p.end()
    ic = QIcon(pm)
    _cache[key] = ic
    return ic


def _poly(p, pts, fill=None):
    poly = QPolygonF([QPointF(x, y) for x, y in pts])
    if fill is not None:
        p.setBrush(fill)
    p.drawPolygon(poly)
    p.setBrush(Qt.NoBrush)


def _draw(p, n, c):
    if n == "play":
        _poly(p, [(7, 5), (19, 12), (7, 19)], c)
    elif n == "pause":
        p.setBrush(c)
        p.drawRoundedRect(QRectF(6, 5, 4, 14), 1, 1)
        p.drawRoundedRect(QRectF(14, 5, 4, 14), 1, 1)
    elif n == "stop":
        p.setBrush(c)
        p.drawRoundedRect(QRectF(6, 6, 12, 12), 2, 2)
    elif n == "import":
        p.drawLine(12, 3, 12, 14)
        p.drawPolyline(QPolygonF([QPointF(7, 9), QPointF(12, 14), QPointF(17, 9)]))
        p.drawPolyline(QPolygonF([QPointF(4, 15), QPointF(4, 20), QPointF(20, 20), QPointF(20, 15)]))
    elif n == "export":
        p.drawLine(12, 14, 12, 3)
        p.drawPolyline(QPolygonF([QPointF(7, 8), QPointF(12, 3), QPointF(17, 8)]))
        p.drawPolyline(QPolygonF([QPointF(4, 15), QPointF(4, 20), QPointF(20, 20), QPointF(20, 15)]))
    elif n == "wand":
        p.drawLine(4, 20, 14, 10)
        for x, y, r in ((17, 6, 3), (8, 6, 1.6), (19, 15, 1.6)):
            p.drawLine(QPointF(x - r, y), QPointF(x + r, y))
            p.drawLine(QPointF(x, y - r), QPointF(x, y + r))
    elif n == "edit":
        path = QPainterPath()
        path.moveTo(4, 20); path.lineTo(5, 15); path.lineTo(15, 5); path.lineTo(19, 9)
        path.lineTo(9, 19); path.closeSubpath()
        p.drawPath(path)
        p.drawLine(13, 7, 17, 11)
    elif n == "home":
        p.drawPolyline(QPolygonF([QPointF(3, 12), QPointF(12, 4), QPointF(21, 12)]))
        p.drawPolyline(QPolygonF([QPointF(6, 10), QPointF(6, 20), QPointF(18, 20), QPointF(18, 10)]))
    elif n == "folder":
        path = QPainterPath()
        path.moveTo(3, 7); path.lineTo(9, 7); path.lineTo(11, 9); path.lineTo(21, 9)
        path.lineTo(21, 19); path.lineTo(3, 19); path.closeSubpath()
        p.drawPath(path)
    elif n == "gear":
        p.drawEllipse(QPointF(12, 12), 3, 3)
        import math
        for k in range(8):
            a = k * math.pi / 4
            p.drawLine(QPointF(12 + 6 * math.cos(a), 12 + 6 * math.sin(a)),
                       QPointF(12 + 9 * math.cos(a), 12 + 9 * math.sin(a)))
        p.drawEllipse(QPointF(12, 12), 6, 6)
    elif n == "undo":
        path = QPainterPath()
        path.moveTo(5, 10); path.cubicTo(9, 4, 19, 5, 19, 13); path.cubicTo(19, 17, 16, 19, 12, 19)
        p.drawPath(path)
        p.drawPolyline(QPolygonF([QPointF(5, 4), QPointF(5, 10), QPointF(11, 10)]))
    elif n == "redo":
        path = QPainterPath()
        path.moveTo(19, 10); path.cubicTo(15, 4, 5, 5, 5, 13); path.cubicTo(5, 17, 8, 19, 12, 19)
        p.drawPath(path)
        p.drawPolyline(QPolygonF([QPointF(19, 4), QPointF(19, 10), QPointF(13, 10)]))
    elif n in ("zoom_in", "zoom_out"):
        p.drawEllipse(QPointF(10, 10), 6, 6)
        p.drawLine(15, 15, 20, 20)
        p.drawLine(7, 10, 13, 10)
        if n == "zoom_in":
            p.drawLine(10, 7, 10, 13)
    elif n == "save":
        p.drawRoundedRect(QRectF(4, 4, 16, 16), 2, 2)
        p.drawRect(QRectF(8, 4, 8, 5))
        p.drawRect(QRectF(7, 13, 10, 7))
    elif n == "sync":
        path = QPainterPath()
        path.moveTo(5, 11); path.cubicTo(5, 4, 16, 2, 19, 9)
        p.drawPath(path)
        path = QPainterPath()
        path.moveTo(19, 13); path.cubicTo(19, 20, 8, 22, 5, 15)
        p.drawPath(path)
        p.drawPolyline(QPolygonF([QPointF(15, 9), QPointF(19, 9), QPointF(19, 5)]))
        p.drawPolyline(QPolygonF([QPointF(9, 15), QPointF(5, 15), QPointF(5, 19)]))
    elif n == "trash":
        p.drawLine(4, 7, 20, 7)
        p.drawPolyline(QPolygonF([QPointF(6, 7), QPointF(7, 20), QPointF(17, 20), QPointF(18, 7)]))
        p.drawPolyline(QPolygonF([QPointF(9, 7), QPointF(9, 4), QPointF(15, 4), QPointF(15, 7)]))
    elif n == "cursor":
        _poly(p, [(6, 3), (6, 19), (10, 15), (13, 21), (15, 20), (12, 14), (18, 14)])
    elif n == "plus":
        p.drawLine(12, 5, 12, 19)
        p.drawLine(5, 12, 19, 12)
    elif n == "eraser":
        _poly(p, [(4, 15), (13, 6), (20, 13), (13, 20), (8, 20)])
        p.drawLine(8, 11, 15, 18)
    elif n == "magnet":
        path = QPainterPath()
        path.moveTo(6, 4); path.lineTo(6, 13); path.cubicTo(6, 21, 18, 21, 18, 13); path.lineTo(18, 4)
        p.drawPath(path)
        p.drawLine(4, 8, 8, 8)
        p.drawLine(16, 8, 20, 8)
    elif n == "check":
        p.drawPolyline(QPolygonF([QPointF(4, 12), QPointF(10, 18), QPointF(20, 6)]))
    elif n == "list":
        for y in (6, 12, 18):
            p.drawLine(9, y, 20, y)
            p.drawPoint(QPointF(5, y))
    elif n == "guitar":
        p.drawEllipse(QPointF(9, 15), 5, 5)
        p.drawLine(12, 12, 20, 4)
        p.drawLine(18, 3, 21, 6)
    else:
        p.drawEllipse(QPointF(12, 12), 8, 8)
