//  GeoReference.swift
//  A cross-section picked on a map, placed in ARKit's world frame.
//
//  Tapping a bank on the camera feed intersects the tap's ray with the water
//  plane, and the error of that intersection grows with the square of the
//  range: `dR = R^2 / h` per radian, so at 60 m from a phone 1.5 m above the
//  water one image pixel is a metre and a fingertip is ten.  A far bank that
//  far away -- or one that is not in view at all, from a bridge in mid-river
//  -- is better taken from a map, where its position does not depend on the
//  range.
//
//  The map is then tied to the world frame by two things the phone measures:
//
//  * where it is: a GPS fix, paired with the ARKit camera position at the
//    moment it arrived, fixes the translation;
//  * which way north is in the world frame: the magnetometer's field, carried
//    into world axes through the ARKit camera's own rotation at the same
//    moment, fixes the rotation about the vertical.  ARKit's frame is
//    gravity-aligned and so is the map's, so nothing else is free.
//
//  GPS is good to a few metres and the compass to a few degrees -- much worse
//  beside steel, and bridges are steel -- so the result can be lined up on the
//  camera afterwards, with two taps that each remove one of those errors:
//
//  * pinning the **near end** where it is seen (close by, where ray-plane
//    intersection is accurate) removes the GPS error;
//  * sighting the **far end** -- tapping it however far away it is -- uses
//    only the tap's *bearing*, which is accurate at any range, and the map's
//    length supplies the distance that the camera cannot.  It removes the
//    compass error.
//
//  With both, neither GPS nor the compass is left in the answer: the map has
//  contributed only the section's length.  Nothing here changes the *scale* of
//  the measurement, which still comes from the water plane alone; a placement
//  error moves the section, and turns its search lines off the flow by the
//  heading error, which is why a large one is worth lining up.
//
//  Plain arithmetic on vectors, with no CoreLocation, CoreMotion or ARKit in
//  it, so it is tested on the Mac against cases with closed-form answers.

import Foundation

// MARK: - points on the Earth

/// A WGS84 latitude and longitude, degrees.
public struct GeoPoint: Codable, Sendable, Equatable, Hashable {
    public var latitude: Double
    public var longitude: Double

    public init(latitude: Double, longitude: Double) {
        self.latitude = latitude
        self.longitude = longitude
    }

    public var isValid: Bool {
        latitude.isFinite && longitude.isFinite && abs(latitude) <= 90 && abs(longitude) <= 180
    }
}

/// East and north metres from an origin, on the WGS84 ellipsoid.
///
/// North is the meridian arc at the origin's radius of curvature; east is the
/// parallel's arc at the latitude halfway between the origin and the point.
/// Over the few hundred metres a survey spans that is good to millimetres --
/// far below what GPS or a map can resolve -- and it is exactly invertible.
/// A sphere would not do: its single radius is wrong by up to half a percent,
/// which is half a metre across a hundred-metre river.
public struct LocalTangentPlane: Sendable, Equatable {
    public let origin: GeoPoint
    /// Metres per degree of latitude at the origin.
    private let northPerDegree: Double

    static let semiMajorAxis = 6_378_137.0
    static let flattening = 1 / 298.257_223_563
    static var eccentricitySquared: Double { flattening * (2 - flattening) }

    public init(origin: GeoPoint) {
        self.origin = origin
        northPerDegree = Self.meridionalRadius(latitude: origin.latitude) * .pi / 180
    }

    /// Radius of curvature along the meridian, metres.
    static func meridionalRadius(latitude: Double) -> Double {
        let s = sin(latitude * .pi / 180)
        let w = 1 - eccentricitySquared * s * s
        return semiMajorAxis * (1 - eccentricitySquared) / (w * w.squareRoot())
    }

    /// Radius of curvature in the prime vertical, metres.
    static func primeVerticalRadius(latitude: Double) -> Double {
        let s = sin(latitude * .pi / 180)
        return semiMajorAxis / (1 - eccentricitySquared * s * s).squareRoot()
    }

    /// Metres per degree of longitude along a parallel.
    static func eastPerDegree(latitude: Double) -> Double {
        primeVerticalRadius(latitude: latitude) * cos(latitude * .pi / 180) * .pi / 180
    }

    /// `p` as metres east and north of the origin.
    public func offset(of p: GeoPoint) -> (east: Double, north: Double) {
        var dLon = p.longitude - origin.longitude
        // The short way round, across the antimeridian if need be.
        dLon -= 360 * (dLon / 360).rounded()
        let mid = 0.5 * (origin.latitude + p.latitude)
        return (dLon * Self.eastPerDegree(latitude: mid),
                (p.latitude - origin.latitude) * northPerDegree)
    }

    /// The point `east` and `north` metres from the origin: `offset`'s inverse.
    public func point(east: Double, north: Double) -> GeoPoint {
        let latitude = origin.latitude + north / northPerDegree
        let mid = 0.5 * (origin.latitude + latitude)
        var longitude = origin.longitude + east / Self.eastPerDegree(latitude: mid)
        longitude -= 360 * (longitude / 360).rounded()
        return GeoPoint(latitude: latitude, longitude: longitude)
    }

    /// Metres between two points near the origin.
    public func distance(_ a: GeoPoint, _ b: GeoPoint) -> Double {
        let (ea, na) = offset(of: a)
        let (eb, nb) = offset(of: b)
        return ((ea - eb) * (ea - eb) + (na - nb) * (na - nb)).squareRoot()
    }
}

// MARK: - plane rotations

extension PlaneVector {
    /// The angle of this vector, `atan2(z, x)`: from world +X towards +Z, the
    /// sense `SectionLayout.flowBearingDegrees` uses.  Seen from above that is
    /// *clockwise*, the way a compass heading turns.
    public var angle: Double { atan2(z, x) }

    /// This vector turned by `radians`, in the sense of `angle`.
    public func rotated(by radians: Double) -> PlaneVector {
        let c = cos(radians), s = sin(radians)
        return PlaneVector(x: x * c - z * s, z: x * s + z * c)
    }
}

/// An angle wrapped into `(-pi, pi]`.
func wrapAngle(_ a: Double) -> Double {
    var r = a.truncatingRemainder(dividingBy: 2 * .pi)
    if r <= -.pi { r += 2 * .pi }
    if r > .pi { r -= 2 * .pi }
    return r
}

// MARK: - the map in the world frame

/// How the map lies in ARKit's world frame: a turn about the vertical and a
/// shift, nothing else.  Both frames are gravity-aligned and metric.
public struct GeoRegistration: Sendable, Equatable {
    public let plane: LocalTangentPlane
    /// Where the tangent plane's origin lies on the water plane.
    public let originWorld: PlanePoint
    /// True north, as a unit vector in world `(x, z)`.
    public let north: PlaneVector

    /// East: a quarter turn clockwise from north, seen from above.  ARKit's
    /// own north-aligned frame (`.gravityAndHeading`) has north along -Z and
    /// east along +X, and this is the relation that holds between them.
    public var east: PlaneVector { north.perpendicular }

    /// The bearing of world -Z, the way a phone held level faces at the start
    /// of a session: degrees clockwise from true north.  For people, not for
    /// arithmetic.
    public var bearingOfWorldMinusZDegrees: Double {
        let toward = PlaneVector(x: 0, z: -1)
        let degrees = atan2(toward.dot(east), toward.dot(north)) * 180 / .pi
        return degrees < 0 ? degrees + 360 : degrees
    }

    public init(origin: GeoPoint, originWorld: PlanePoint, north: PlaneVector) throws {
        guard origin.isValid else {
            throw SurveyError.invalid("the map's origin is not a valid latitude and longitude")
        }
        guard originWorld.x.isFinite, originWorld.z.isFinite else {
            throw SurveyError.invalid("the map's origin is not a finite world point")
        }
        plane = LocalTangentPlane(origin: origin)
        self.originWorld = originWorld
        self.north = try north.normalised()
    }

    private init(plane: LocalTangentPlane, originWorld: PlanePoint, north: PlaneVector) {
        self.plane = plane
        self.originWorld = originWorld
        self.north = north
    }

    /// Where a point on the map lies on the water plane.
    public func world(_ p: GeoPoint) -> PlanePoint {
        let (e, n) = plane.offset(of: p)
        return originWorld + east * e + north * n
    }

    /// Where a point on the water plane lies on the map.
    public func geo(_ w: PlanePoint) -> GeoPoint {
        let d = w - originWorld
        return plane.point(east: d.dot(east), north: d.dot(north))
    }

    /// The same registration with the world shifted by `v`.
    public func translated(by v: PlaneVector) -> GeoRegistration {
        GeoRegistration(plane: plane, originWorld: originWorld + v, north: north)
    }

    /// The same registration with the world turned by `radians` about `pivot`,
    /// in the sense of `PlaneVector.angle`.
    public func rotated(by radians: Double, about pivot: PlanePoint) -> GeoRegistration {
        let arm = (originWorld - pivot).rotated(by: radians)
        return GeoRegistration(plane: plane, originWorld: pivot + arm,
                               north: north.rotated(by: radians))
    }
}

// MARK: - north, from the compass

/// A 3-vector in some named frame; plain storage.
public struct Vector3: Sendable, Equatable {
    public var x: Double
    public var y: Double
    public var z: Double
    public init(x: Double, y: Double, z: Double) { self.x = x; self.y = y; self.z = z }

    public var length: Double { (x * x + y * y + z * z).squareRoot() }
    public func dot(_ o: Vector3) -> Double { x * o.x + y * o.y + z * o.z }
}

/// One compass reading in world axes.
public struct CompassReading: Sendable, Equatable {
    /// True north on the water plane, unit length.
    public let north: PlaneVector
    /// Angle between the motion sensor's gravity and ARKit's -Y, degrees.  The
    /// two describe the same phone at the same moment, so anything more than
    /// a degree or two means they were not the same moment, or not the same
    /// axes.
    public let tiltMismatchDegrees: Double
    /// Strength of the field, microtesla.  The Earth's is 25 to 65 anywhere;
    /// much outside that, something magnetic nearby is distorting it.
    public let fieldMicrotesla: Double
    /// The part of the field along the water plane, microtesla.  Only this
    /// part says where north is.
    public let horizontalMicrotesla: Double
}

/// A vector in the phone's own axes -- Core Motion's: +X right and +Y up the
/// screen held in portrait, +Z out of the screen -- in ARKit's camera axes.
///
/// ARKit documents its camera's +X as running "along the long axis of the
/// device, from the front-facing camera toward the Home button" -- down the
/// portrait screen, the phone's -Y -- and its +Z as out of the screen, the
/// phone's +Z; +Y completes the right-handed set, the phone's +X.
public func cameraAxes(fromDevice v: Vector3) -> (x: Double, y: Double, z: Double) {
    (-v.y, v.x, v.z)
}

/// The inverse of `cameraAxes(fromDevice:)`.
public func deviceAxes(fromCamera v: (x: Double, y: Double, z: Double)) -> Vector3 {
    Vector3(x: v.y, y: -v.x, z: v.z)
}

/// True north in ARKit's world frame, from one moment's motion-sensor reading
/// and the ARKit camera pose at the same moment.
///
/// - Parameters:
///   - gravity: Core Motion's gravity, in the phone's axes; any length, pointing down.
///   - magneticField: the calibrated field, in the phone's axes, microtesla.
///   - pose: ARKit's world-from-camera transform.
///   - declinationDegrees: how far magnetic north lies east of true north.
///
/// Both vectors are in the phone's own axes, so the camera's rotation carries
/// them into the world without any attitude convention being involved; the
/// field's horizontal part there is magnetic north, wherever the phone points.
/// `nil` when the field has no usable horizontal part.
public func compassReading(
    gravity: Vector3,
    magneticField: Vector3,
    pose: CameraPose,
    declinationDegrees: Double
) -> CompassReading? {
    guard gravity.length > 1e-6, magneticField.length > 1e-6,
          declinationDegrees.isFinite else { return nil }
    let down = pose.rotateToWorld(cameraAxes(fromDevice: gravity))
    let field = pose.rotateToWorld(cameraAxes(fromDevice: magneticField))
    let cosTilt = max(-1, min(1, -down.y / gravity.length))
    let horizontal = PlaneVector(x: field.x, z: field.z)
    guard horizontal.length > 1e-6, let magnetic = try? horizontal.normalised() else { return nil }
    // Magnetic north lies `declination` clockwise of true north, so true north
    // is magnetic north turned back by it; clockwise is +angle in this frame.
    let north = magnetic.rotated(by: -declinationDegrees * .pi / 180)
    return CompassReading(north: north,
                          tiltMismatchDegrees: acos(cosTilt) * 180 / .pi,
                          fieldMicrotesla: magneticField.length,
                          horizontalMicrotesla: horizontal.length)
}

/// North in the world frame, averaged over the readings of the last few seconds.
public struct CompassEstimate: Sendable, Equatable {
    public let north: PlaneVector
    /// Standard deviation of the readings kept, degrees: how steady the compass is.
    public let spreadDegrees: Double
    public let readings: Int
}

/// Collects compass readings and gives a robust average of the recent ones.
///
/// North in the world frame does not change while the session runs -- the
/// world frame is fixed -- so every reading estimates the same angle and the
/// average only gets better, apart from the slow yaw drift of tracking, which
/// the window keeps out.  Readings far from the rest -- a hand swinging past
/// between the motion and the camera samples -- are dropped.
public struct CompassAverager: Sendable {
    public let windowSeconds: Double
    public let minimumReadings: Int
    private var readings: [(time: Double, angle: Double)] = []

    public init(windowSeconds: Double = 15, minimumReadings: Int = 15) {
        self.windowSeconds = windowSeconds
        self.minimumReadings = minimumReadings
    }

    public mutating func add(_ north: PlaneVector, at time: Double) {
        guard north.length > 0, time.isFinite else { return }
        readings.append((time, north.angle))
        readings.removeAll { $0.time < time - windowSeconds }
    }

    public mutating func reset() { readings.removeAll() }

    public var count: Int { readings.count }

    public var estimate: CompassEstimate? {
        guard readings.count >= minimumReadings else { return nil }
        let angles = readings.map(\.angle)
        // The circular mean, then the median about it, which a few wild
        // readings cannot drag.
        let mean = atan2(angles.reduce(0) { $0 + sin($1) }, angles.reduce(0) { $0 + cos($1) })
        let centre = wrapAngle(mean + median(angles.map { wrapAngle($0 - mean) }))
        let deviations = angles.map { wrapAngle($0 - centre) }
        let mad = median(deviations.map(abs))
        let limit = max(3 * 1.4826 * mad, 1 * .pi / 180)
        let kept = deviations.filter { abs($0) <= limit }
        guard kept.count >= minimumReadings / 2, !kept.isEmpty else { return nil }
        let offset = kept.reduce(0, +) / Double(kept.count)
        let variance = kept.reduce(0) { $0 + ($1 - offset) * ($1 - offset) }
            / Double(max(kept.count - 1, 1))
        let angle = centre + offset
        return CompassEstimate(north: PlaneVector(x: cos(angle), z: sin(angle)),
                               spreadDegrees: variance.squareRoot() * 180 / .pi,
                               readings: kept.count)
    }

    private func median(_ values: [Double]) -> Double {
        let s = values.sorted()
        guard !s.isEmpty else { return 0 }
        return s.count % 2 == 1 ? s[s.count / 2] : 0.5 * (s[s.count / 2 - 1] + s[s.count / 2])
    }
}

// MARK: - lining the map up on the camera

/// A bearing taken on the camera: from where the camera stood, the direction
/// of a tap, along the water plane.  Its range is not part of it.
public struct Sighting: Sendable, Equatable {
    public var from: PlanePoint
    public var direction: PlaneVector

    public init(from: PlanePoint, direction: PlaneVector) {
        self.from = from
        self.direction = direction
    }

    /// The bearing from `from` through `point`.
    public init(from: PlanePoint, through point: PlanePoint) {
        self.init(from: from, direction: point - from)
    }
}

public enum MapPlacementError: Error, Equatable, CustomStringConvertible {
    /// The two ends picked on the map are the same point.
    case zeroLength
    /// The far-end sighting passes too far from the pinned near end for a
    /// section of the map's length to reach it.
    case sightingMisses(closestM: Double, lengthM: Double)
    /// The far-end sighting points back at the camera's own position.
    case sightingDegenerate

    public var description: String {
        switch self {
        case .zeroLength:
            return "the two ends picked on the map are the same point"
        case .sightingMisses(let closest, let length):
            return "a section \(String(format: "%.1f", length)) m long from the pinned near end "
                + "cannot reach the far end you tapped: the sighting passes "
                + "\(String(format: "%.1f", closest)) m from the near end. Check both taps."
        case .sightingDegenerate:
            return "the far-end tap gives no direction from where the camera is"
        }
    }
}

/// A map section in the world, and how far lining it up moved it.
public struct MapSectionPlacement: Sendable, Equatable {
    public let start: PlanePoint
    public let end: PlanePoint
    /// The registration after lining up; `world` and `geo` through it agree
    /// with `start` and `end`.
    public let registration: GeoRegistration
    /// How far lining up moved each end from where GPS and the compass put it.
    public let startShiftM: Double
    public let endShiftM: Double
    /// How far lining up turned the map, degrees.
    public let turnDegrees: Double

    public var lengthM: Double { RiveloKit.distance(start, end) }
}

/// Place a cross-section picked on a map, lined up by whatever has been tapped
/// on the camera.
///
/// - `startPin` alone: shift the map so the near end lies on the pin.
/// - `endSighting` alone: turn the map about the camera until the far end lies
///   on the sighting, which leaves its range from the camera unchanged.
/// - both: shift to the pin, then turn about it until the far end lies on the
///   sighting -- at the map's length from the pin, where the sighting crosses
///   that circle.  Of two crossings, the one nearer where the compass put it.
public func placeMapSection(
    start: GeoPoint,
    end: GeoPoint,
    registration measured: GeoRegistration,
    startPin: PlanePoint? = nil,
    endSighting: Sighting? = nil
) throws -> MapSectionPlacement {
    var r = measured
    let lengthM = measured.plane.distance(start, end)
    guard lengthM > 1e-6 else { throw MapPlacementError.zeroLength }

    if let pin = startPin {
        r = r.translated(by: pin - r.world(start))
    }
    if let sighting = endSighting {
        guard let d = try? sighting.direction.normalised() else {
            throw MapPlacementError.sightingDegenerate
        }
        let e0 = r.world(end)
        if let pin = startPin {
            // |C + t d - P| = L, for t > 0.
            let w = sighting.from - pin
            let b = d.dot(w)
            let c = w.dot(w) - lengthM * lengthM
            let disc = b * b - c
            let closest = max(w.dot(w) - b * b, 0).squareRoot()
            guard disc >= 0 else {
                throw MapPlacementError.sightingMisses(closestM: closest, lengthM: lengthM)
            }
            let roots = [-b - disc.squareRoot(), -b + disc.squareRoot()].filter { $0 > 0 }
            guard let target = roots.map({ sighting.from + d * $0 })
                .min(by: { RiveloKit.distance($0, e0) < RiveloKit.distance($1, e0) }) else {
                throw MapPlacementError.sightingMisses(closestM: closest, lengthM: lengthM)
            }
            let turn = wrapAngle((target - pin).angle - (e0 - pin).angle)
            r = r.rotated(by: turn, about: pin)
        } else {
            let arm = e0 - sighting.from
            guard arm.length > 1e-6 else { throw MapPlacementError.sightingDegenerate }
            r = r.rotated(by: wrapAngle(d.angle - arm.angle), about: sighting.from)
        }
    }

    let s = r.world(start), e = r.world(end)
    return MapSectionPlacement(
        start: s, end: e, registration: r,
        startShiftM: RiveloKit.distance(s, measured.world(start)),
        endShiftM: RiveloKit.distance(e, measured.world(end)),
        turnDegrees: wrapAngle(r.north.angle - measured.north.angle) * 180 / .pi)
}

/// How far a point `rangeM` from the phone may lie from where GPS and the
/// compass put it, before any lining up: the two errors in quadrature.
public func mapPlacementUncertaintyM(rangeM: Double, gpsAccuracyM: Double,
                                     headingSigmaDegrees: Double) -> Double {
    let turn = rangeM * headingSigmaDegrees * .pi / 180
    return (gpsAccuracyM * gpsAccuracyM + turn * turn).squareRoot()
}

// MARK: - export

/// What the exports record of a section picked on a map.
public struct SectionGeo: Sendable, Equatable {
    /// The ends as picked on the map.
    public let start: GeoPoint
    public let end: GeoPoint
    /// The registration the recording used, after any lining up: every world
    /// point -- each station -- goes through it to the map.
    public let registration: GeoRegistration
    public let gpsAccuracyM: Double
    public let headingSigmaDegrees: Double
    public let nearEndPinned: Bool
    public let farEndSighted: Bool

    public init(start: GeoPoint, end: GeoPoint, registration: GeoRegistration,
                gpsAccuracyM: Double, headingSigmaDegrees: Double,
                nearEndPinned: Bool, farEndSighted: Bool) {
        self.start = start
        self.end = end
        self.registration = registration
        self.gpsAccuracyM = gpsAccuracyM
        self.headingSigmaDegrees = headingSigmaDegrees
        self.nearEndPinned = nearEndPinned
        self.farEndSighted = farEndSighted
    }

    /// How the map was tied to the world, in words.
    public var placedBy: String {
        switch (nearEndPinned, farEndSighted) {
        case (true, true):
            return "the near end pinned and the far end sighted on the camera; "
                + "the map gave the length"
        case (true, false):
            return "the near end pinned on the camera; the compass "
                + "(±\(String(format: "%.0f", headingSigmaDegrees))°) gave the direction"
        case (false, true):
            return "GPS (±\(String(format: "%.0f", gpsAccuracyM)) m) and the far end sighted "
                + "on the camera"
        case (false, false):
            return "GPS (±\(String(format: "%.0f", gpsAccuracyM)) m) and the compass "
                + "(±\(String(format: "%.0f", headingSigmaDegrees))°)"
        }
    }
}
