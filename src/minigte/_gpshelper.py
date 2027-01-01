#
# 17/02/2019
# Juan M. Casillas <juanm.casillas@gmail.com>
# https://github.com/juanmcasillas/gopro2gpx.git
#
# Released under GNU GENERAL PUBLIC LICENSE v3. (Use at your own risk)
#
# Modified 2026 by Christophe Veber for minigte
# (https://github.com/cveber-dot/minigte), a fork of gopro2gpx:
#   - GPSPoint's default time is the creation time instead of the import time
#   - GPSPoint holds the 3D speed, GPS fix and dilution of precision
#   - heart rate, cadence, distance, power and temperature removed: they were always 0
#   - times are written with 3 decimals instead of 6
#   - KML: camera name, time and number of points instead of placeholder texts
#   - the camera name is escaped in GPX and KML
#   - GPX is valid according to the schema: no <fourcc_type>, no numbers with exponent
#   - GPX: only the namespaces that are used, no empty <gpxx:TrackPointExtension/>
#   - GPX: creator is minigte, and the track has a description
#   - GPX has the GPS fix and DOP
#   - CSV has the columns of the DataFrame, including 3D speed, GPS fix and DOP
#   - DashWare CSV export removed: it was not used
#


from datetime import datetime
from decimal import Decimal
import io
import csv
from xml.sax.saxutils import escape

from ._table import GPS_COLUMNS

# GPS fix in GPX
GPX_FIX = {0: "none", 2: "2d", 3: "3d"}


class GPSPoint:
    def __init__(self, latitude=0.0, longitude=0.0, elevation=0.0, time=None, speed=0.0, name='',
                 speed3d=None, fix=None, dop=None):
        self.latitude = latitude
        self.longitude = longitude
        self.elevation = elevation
        # Default to the creation time (not the import time, as a default argument would).
        self.time = time if time is not None else datetime.now()
        self.speed = speed
        # GPS quality and 3D speed; None if not recorded
        self.speed3d = speed3d
        self.fix = fix  # 0: no fix, 2: 2D, 3: 3D
        self.dop = dop  # dilution of precision, under 5 is good
        self.name = name
        # number of the GPS sample in the file, counting skipped ones; None if unknown
        self._index = None


def UTCTime(timedata):
    #
    # time comes: 2014-05-30 20:11:27.200
    # should be formatted to 2014-05-30T20:11:17.200Z
    #

    # The cameras record no more than milliseconds.
    return timedata.strftime("%Y-%m-%dT%H:%M:%S") + ".%03dZ" % (timedata.microsecond // 1000)


def _prioritize_gps9(points):
    """
    Función auxiliar para priorizar puntos GPS9 sobre GPS5
    Si hay puntos GPS9, filtra solo esos puntos
    Si no hay puntos GPS9, devuelve todos los puntos (GPS5)
    """
    # Verificar si hay puntos GPS9
    has_gps9 = any(p.name == "GPS9" for p in points)
    
    # Si hay puntos GPS9, filtrar solo esos puntos
    if has_gps9:
        filtered_points = [p for p in points if p.name == "GPS9"]
        if filtered_points:  # Asegurarse de que hay puntos después del filtrado
            return filtered_points
    
    # Si no hay puntos GPS9 o el filtrado no dejó puntos, devolver todos los puntos originales
    return points

def generate_CSV(points, source="GPS9"):
    """
    The columns are those of Track.to_dataframe(), without STMP and datetime.

    source is the GPS record type for the column names if there are no points.
    """
    # Priorizar puntos GPS9 sobre GPS5
    filtered_points = _prioritize_gps9(points)
    if filtered_points:
        source = filtered_points[0].name

    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_ALL)
    writer.writerow([f"{source}_{column}" for column in GPS_COLUMNS])
    for p in filtered_points:
        writer.writerow([UTCTime(p.time) if column == "time" else getattr(p, column) for column in GPS_COLUMNS])
    return output.getvalue()

def _track_texts(points, device, time_shift):
    """Return name, summary and source of a track for the headers of GPX and KML."""
    if not points:
        return device, "No GPS points.", f"Recorded with {device}"
    start, end = points[0].time, points[-1].time
    # Shifted times may be local times.
    utc = "" if time_shift else " UTC"
    name = f"{device}, {start:%Y-%m-%d %H:%M}{utc}"
    end_text = f"{end:%H:%M:%S}" if end.date() == start.date() else f"{end:%Y-%m-%d %H:%M:%S}"
    count = "1 GPS point" if len(points) == 1 else f"{len(points)} GPS points"
    source = f"Recorded with {device}" + (f" ({points[0].name})" if points[0].name else "")
    return name, f"{count}, {start:%Y-%m-%d %H:%M:%S} to {end_text}{utc}.", source


def _decimal(value):
    """Write a number without exponent: XML Schema does not allow 5e-05 in a decimal."""
    text = str(value)
    return format(Decimal(text), 'f') if 'e' in text else text


def generate_GPX(points, start_time=None, device="Unknown", time_shift=0):
    """
    Creates a GPX in 1.1 Format

    device and time_shift (seconds, already added to the points) are only used for the texts.
    """
    # Priorizar puntos GPS9 sobre GPS5
    filtered_points = _prioritize_gps9(points)
    
    if not filtered_points:
        return ""

    if start_time is None:
        start_time = filtered_points[0].time

    xml  = '<?xml version="1.0" encoding="UTF-8"?>\n'
    gpx_attr = [
        'xmlns="http://www.topografix.com/GPX/1/1"',
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"',
        'xmlns:gpxtpx="http://www.garmin.com/xmlschemas/TrackPointExtension/v2"',
        'creator="minigte"',
        'version="1.1"',
        # pairs of namespace and schema
        'xsi:schemaLocation="http://www.topografix.com/GPX/1/1 http://www.topografix.com/GPX/1/1/gpx.xsd'
        ' http://www.garmin.com/xmlschemas/TrackPointExtension/v2'
        ' http://www8.garmin.com/xmlschemas/TrackPointExtensionv2.xsd"',
    ]

  	# BASECAMP:
  	# - doesn't support tags:
  	# <gpxtpx:speed>1.0</gpxtpx:speed>

    xml += "<gpx " + " ".join(gpx_attr) + ">\n"

    xml += "<metadata>\n"
    xml += "  <time>%s</time>\n" % UTCTime(start_time)
    xml += "</metadata>\n"
    xml += "<trk>\n"
    name, summary, source = _track_texts(filtered_points, device, time_shift)
    xml += "  <name>%s</name>\n" % escape(name)
    xml += "  <desc>%s</desc>\n" % escape(f"{summary} {source}. Created with minigte.")
    xml += "<trkseg>\n"

    #
    # add the points
    #

    #  <trkpt lat="40.327363333" lon="-3.760243333">
    #    <time>2014-06-26T18:40:45Z</time>
    #    <fix>2d</fix>
    #    <sat>7</sat>
    #  </trkpt>

    for p in filtered_points:
        speed = p.speed

        pts  = '	<trkpt lat="%s" lon="%s">\n' % (_decimal(p.latitude), _decimal(p.longitude))
        pts += '		<ele>%s</ele>\n' % _decimal(p.elevation)
        pts += '		<time>%s</time>\n' % UTCTime(p.time)
        if p.fix in GPX_FIX:
            pts += '		<fix>%s</fix>\n' % GPX_FIX[p.fix]
        if p.dop is not None:
            # GoPro does not tell which DOP it is: most likely the one of the position.
            pts += '		<pdop>%s</pdop>\n' % _decimal(p.dop)
        pts += '		<extensions>\n'
        pts += '		<gpxtpx:TrackPointExtension>\n'
        pts += '		    <gpxtpx:speed>%s</gpxtpx:speed>\n' % speed
        pts += '		   </gpxtpx:TrackPointExtension>\n'
        pts += '		</extensions>\n'
        pts += '	</trkpt>\n'

        xml += pts

    xml += "</trkseg>\n"
    xml += "</trk>\n"
    xml += "</gpx>\n"

    return xml



def generate_KML(gps_points, device="Unknown", time_shift=0):
    """
    device and time_shift (seconds, already added to the points) are only used for the texts.

    use this for color
    http://www.zonums.com/gmaps/kml_color/
    """
    # Priorizar puntos GPS9 sobre GPS5
    filtered_points = _prioritize_gps9(gps_points)

    kml_template = """<?xml version="1.0" encoding="UTF-8"?>
    <kml xmlns="http://www.opengis.net/kml/2.2"> <Document>
    <name>%s</name>
    <description>%s</description>
    <Style id="yellowLineGreenPoly">
        <LineStyle>
            <color>FF1400BE</color>
            <width>4</width>
            </LineStyle>
        <PolyStyle>
            <color>7f00ff00</color>
        </PolyStyle>
    </Style>
    <Placemark>
        <name>GPS track</name>
        <description>%s</description>
        <styleUrl>#yellowLineGreenPoly</styleUrl>
        <LineString>
            <extrude>1</extrude>
            <tessellate>1</tessellate>
            <altitudeMode>absolute</altitudeMode>
            <coordinates>
                %s
            </coordinates>
        </LineString>
    </Placemark>
    </Document>
    </kml>
    """


    lines = []
    for p in filtered_points:
        s = "%s,%s,%s" % (p.longitude, p.latitude, p.elevation)
        lines.append(s)

    coords = '\n'.join(lines)
    name, summary, source = _track_texts(filtered_points, device, time_shift)
    kml = kml_template % (escape(name), escape(f"{summary} Created with minigte."), escape(source), coords)
    return kml
