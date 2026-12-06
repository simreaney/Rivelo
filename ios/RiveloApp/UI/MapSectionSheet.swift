//  MapSectionSheet.swift
//  Picking the cross-section on a map, for banks too far to tap on the camera.
//
//  A tap on the camera feed meets the water plane at a point whose error grows
//  with the square of its range, so a far bank fifty metres off can only be
//  tapped to within metres, and a bank out of view not at all.  On a map
//  neither matters.  The two ends picked here go to the world frame through
//  GPS and the compass (`GeoRegistrar`), and the section screen then draws
//  them on the camera, where they can be lined up -- see `SurveyModel`'s
//  `beginLiningUp` and `RiveloKit.placeMapSection`.
//
//  The map is the satellite view by default, where the water's edge can be
//  seen; it needs a data connection, so open it before walking out of signal.

import CoreLocation
import MapKit
import RiveloKit
import SwiftUI
import UIKit

struct MapSectionSheet: View {
    @EnvironmentObject private var model: SurveyModel
    @ObservedObject var registrar: GeoRegistrar
    @Environment(\.dismiss) private var dismiss

    @State private var start: GeoPoint?
    @State private var end: GeoPoint?
    @State private var position: MapCameraPosition = .userLocation(fallback: .automatic)
    @State private var satellite = true
    /// Set once the map has been framed on the user or the picks, so a later
    /// fix does not move a map the user has already moved.
    @State private var framed = false

    var body: some View {
        NavigationStack {
            MapReader { proxy in
                Map(position: $position) {
                    UserAnnotation()
                    if let start, let end {
                        MapPolyline(coordinates: [start.coordinate, end.coordinate])
                            .stroke(.red, lineWidth: 3)
                    }
                    if let start {
                        Annotation("Near bank", coordinate: start.coordinate, anchor: .center) {
                            EndMarker()
                        }
                    }
                    if let end {
                        Annotation("Far bank", coordinate: end.coordinate, anchor: .center) {
                            EndMarker()
                        }
                    }
                }
                .mapStyle(satellite ? .hybrid(elevation: .flat) : .standard(elevation: .flat))
                .mapControls {
                    MapUserLocationButton()
                    MapCompass()
                    MapScaleView()
                }
                .onTapGesture { point in
                    guard let c = proxy.convert(point, from: .local) else { return }
                    place(GeoPoint(latitude: c.latitude, longitude: c.longitude))
                }
            }
            .safeAreaInset(edge: .bottom) { panel }
            .navigationTitle("Cross-section on a map")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Cancel") { dismiss() }
                }
                ToolbarItem(placement: .primaryAction) {
                    Picker("Map style", selection: $satellite) {
                        Image(systemName: "globe.europe.africa.fill").tag(true)
                        Image(systemName: "map").tag(false)
                    }
                    .pickerStyle(.segmented)
                }
            }
        }
        .onAppear {
            if let picks = model.mapPicks, start == nil, end == nil {
                start = picks.start
                end = picks.end
                frame(on: picks)
            }
            registrar.start()
        }
        .onDisappear { registrar.stop() }
        .onChange(of: registrar.location) { _, location in
            guard !framed, !position.positionedByUser, let location else { return }
            framed = true
            position = .region(MKCoordinateRegion(center: location.coordinate,
                                                  latitudinalMeters: 300,
                                                  longitudinalMeters: 300))
        }
    }

    // MARK: - picking

    /// The near bank first, then the far bank; after that a tap moves
    /// whichever end it is nearer.
    private func place(_ p: GeoPoint) {
        let plane = LocalTangentPlane(origin: p)
        if start == nil {
            start = p
        } else if let start, end == nil {
            // A double tap's first half lands where the first end already is.
            if plane.distance(start, p) >= 1 { end = p }
        } else if let start, let end {
            if plane.distance(p, start) <= plane.distance(p, end) {
                if plane.distance(p, end) >= 1 { self.start = p }
            } else if plane.distance(p, start) >= 1 {
                self.end = p
            }
        }
    }

    private func frame(on picks: MapPicks) {
        framed = true
        let span = max(LocalTangentPlane(origin: picks.start).distance(picks.start, picks.end) * 2.5,
                       150)
        let centre = CLLocationCoordinate2D(
            latitude: 0.5 * (picks.start.latitude + picks.end.latitude),
            longitude: 0.5 * (picks.start.longitude + picks.end.longitude))
        position = .region(MKCoordinateRegion(center: centre, latitudinalMeters: span,
                                              longitudinalMeters: span))
    }

    private var lengthM: Double? {
        guard let start, let end else { return nil }
        return LocalTangentPlane(origin: start).distance(start, end)
    }

    private var instruction: String {
        switch (start, end) {
        case (nil, _):
            return "Tap the near bank at the water's edge, where the section starts. Zoom in "
                + "close: the map is as precise as you can see on it."
        case (_, nil):
            return "Now tap the far bank at the water's edge, where the section ends."
        default:
            return "Tap near either end to move it."
        }
    }

    // MARK: - the panel

    private var panel: some View {
        VStack(alignment: .leading, spacing: 9) {
            Text(instruction)
                .font(.subheadline)
                .fixedSize(horizontal: false, vertical: true)

            if let lengthM {
                Text("Section on the map: \(decimals(lengthM, 1)) m")
                    .font(.callout.monospacedDigit().weight(.semibold))
            }

            locationStatus
            compassStatus
            placementEstimate

            HStack(spacing: 10) {
                Button {
                    start = nil
                    end = nil
                } label: {
                    Label("Clear", systemImage: "trash")
                        .frame(maxWidth: .infinity).padding(.vertical, 12)
                }
                .background(.white.opacity(0.14), in: RoundedRectangle(cornerRadius: 12))
                .disabled(start == nil)

                PrimaryButton(title: "Use this section", systemImage: "checkmark",
                              enabled: start != nil && end != nil && registrar.fix != nil) {
                    guard let start, let end, let fix = registrar.fix else { return }
                    if model.useMapSection(MapPicks(start: start, end: end), fix: fix) {
                        dismiss()
                    }
                }
            }
        }
        .padding(14)
        .background(.regularMaterial)
    }

    @ViewBuilder private var locationStatus: some View {
        switch registrar.authorization {
        case .denied, .restricted:
            VStack(alignment: .leading, spacing: 6) {
                Label("Location is off for Rivelo, so the map cannot be tied to the camera.",
                      systemImage: "location.slash")
                    .font(.caption).foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
                if let settings = URL(string: UIApplication.openSettingsURLString) {
                    Button("Open Settings") { UIApplication.shared.open(settings) }
                        .font(.caption.weight(.semibold))
                }
            }
        case .notDetermined:
            Label("Allow Rivelo to use your location when asked: it ties the map to the camera.",
                  systemImage: "location")
                .font(.caption)
                .fixedSize(horizontal: false, vertical: true)
        default:
            if let location = registrar.location {
                let accuracy = location.horizontalAccuracy
                Label("Your position: ±\(decimals(accuracy, 0)) m", systemImage: "location.fill")
                    .font(.caption)
                    .foregroundStyle(accuracy <= 10 ? .green : .orange)
            } else {
                HStack(spacing: 8) {
                    ProgressView()
                    Text("Finding your position…").font(.caption)
                }
            }
        }
    }

    @ViewBuilder private var compassStatus: some View {
        if let note = registrar.compassNote {
            Label(note, systemImage: "exclamationmark.triangle")
                .font(.caption).foregroundStyle(.orange)
                .fixedSize(horizontal: false, vertical: true)
        }
        if let fix = registrar.fix {
            Label("Compass: ±\(decimals(fix.headingSigmaDegrees, 0))°", systemImage: "safari")
                .font(.caption)
                .foregroundStyle(fix.headingSigmaDegrees <= 5 ? .green : .orange)
        } else if registrar.compassNote == nil {
            HStack(spacing: 8) {
                ProgressView()
                Text("Reading the compass: hold the phone steady for a moment…").font(.caption)
            }
        }
    }

    /// How far out the section could be, placed from here, before lining up.
    @ViewBuilder private var placementEstimate: some View {
        if let start, let end, let fix = registrar.fix {
            let plane = fix.registration.plane
            let range = max(plane.distance(plane.origin, start), plane.distance(plane.origin, end))
            let worst = mapPlacementUncertaintyM(rangeM: range, gpsAccuracyM: fix.gpsAccuracyM,
                                                 headingSigmaDegrees: fix.headingSigmaDegrees)
            Label("Placed from here, the section may be out by up to about "
                  + "\(decimals(worst, 0)) m. On the camera you can line its ends up "
                  + "to take that out.", systemImage: "scope")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

/// A section end on the map: big enough to see on satellite imagery, small
/// enough not to hide the water's edge.
private struct EndMarker: View {
    var body: some View {
        Circle()
            .fill(.red)
            .frame(width: 14, height: 14)
            .overlay(Circle().stroke(.white, lineWidth: 2.5))
            .shadow(radius: 2)
    }
}

extension GeoPoint {
    var coordinate: CLLocationCoordinate2D {
        CLLocationCoordinate2D(latitude: latitude, longitude: longitude)
    }
}
