//  SectionScreen.swift
//  Tapping the cross-section, and seeing it in metres immediately.
//
//  Each tap is a ray through the camera intrinsics intersected with the water
//  plane, so the width appears in metres the moment the second tap lands -- no
//  tape, no control points, no altitude.  That immediacy is the point: a width
//  that reads 2 m when the river is 20 m wide tells the user the water level is
//  wrong *before* they record.
//
//  When a bank is too far to tap well -- the error of a tap grows with the
//  square of its range -- or out of view altogether, the section can be picked
//  on a map instead (`MapSectionSheet`), drawn here where GPS and the compass
//  put it, and lined up by tapping its ends.

import ARKit
import RiveloKit
import SwiftUI

struct SectionScreen: View {
    @EnvironmentObject private var model: SurveyModel
    @EnvironmentObject private var capture: ARCaptureSession
    @State private var showingMap = false

    var body: some View {
        ZStack {
            // The feed, the overlay, the tap target and the projector share
            // one full-screen coordinate space; see `CameraFeed`.
            CameraFeed(session: capture.session, onTap: tap) { size in
                if let projector = projector(viewportSize: size) {
                    SectionOverlay(projector: projector,
                                   start: model.sectionStart,
                                   end: model.sectionEnd,
                                   layout: model.layout,
                                   downstream: model.downstream,
                                   waterPolygon: model.waterPolygon,
                                   highlighted: liningUp)
                }
            }

            VStack {
                StatusBanners()
                Spacer()
                controls
            }
            .padding(16)
        }
        .sheet(isPresented: $showingMap) {
            MapSectionSheet(registrar: model.geoRegistrar)
                .environmentObject(model)
        }
    }

    /// The end of the map's section a tap will move, while one is being lined up.
    private var liningUp: PlanePoint? {
        switch model.pickTarget {
        case .alignStart: return model.sectionStart
        case .alignEnd:   return model.sectionEnd
        default:          return nil
        }
    }

    private var isLiningUp: Bool { liningUp != nil }

    private func projector(viewportSize: CGSize) -> OverlayProjector? {
        guard let camera = capture.camera, let plane = model.plane else { return nil }
        return OverlayProjector(camera: camera, planeY: plane.y,
                                orientation: currentInterfaceOrientation(),
                                viewportSize: viewportSize)
    }

    /// The unprojection can fail -- a tap above the horizon hits no plane --
    /// and saying so is better than silently ignoring it.
    private func tap(at location: CGPoint, viewportSize: CGSize) {
        // The far end of a section from the map is sighted along the tap's
        // ray, which need not meet the water: only its bearing is used.
        if model.pickTarget == .alignEnd, let projector = projector(viewportSize: viewportSize) {
            if let sighting = projector.sighting(at: location) {
                model.sightMapSectionEnd(sighting, seenFrom: CameraSnapshot(projector.camera))
            } else {
                model.tapHint = "That tap gives no direction: tap the far bank's edge itself."
            }
            return
        }
        guard let projector = projector(viewportSize: viewportSize),
              let world = projector.world(at: location) else {
            model.tapMissed()
            return
        }
        // The view the tap was made in is the one the user is aiming at the
        // section from: the layout is built from it.
        model.handleTap(world: world, seenFrom: CameraSnapshot(projector.camera))
    }

    private var controls: some View {
        OverlayCard {
            VStack(alignment: .leading, spacing: 10) {
                Text(model.pickTarget.prompt)
                    .font(.subheadline)
                    .fixedSize(horizontal: false, vertical: true)

                if let hint = model.tapHint {
                    Label(hint, systemImage: "hand.tap")
                        .font(.caption).foregroundStyle(.orange)
                        .fixedSize(horizontal: false, vertical: true)
                }

                mapStatus

                if model.pickTarget == .waterOutline {
                    waterOutlineStatus
                }

                if let width = model.sectionWidthM {
                    HStack(spacing: 18) {
                        Metric(label: "Section", value: "\(decimals(width, 2)) m")
                        if let plane = model.plane, let camera = capture.camera {
                            let projection = camera.projection(onto: plane)
                            Metric(label: "Camera",
                                   value: "\(decimals(projection.cameraHeightM, 2)) m up")
                        }
                        if let layout = model.layout, let far = layout.searchLines.last {
                            Metric(label: "Far station",
                                   value: "\(decimals(far.rangeM, 1)) m away")
                        }
                    }
                }

                if let layout = model.layout {
                    scaleNote(layout: layout)
                    if !layout.stationsOutsideFrame.isEmpty {
                        Label("\(layout.stationsOutsideFrame.count) search line(s) fall "
                            + "outside the frame. Step back, shorten the search lines, or "
                            + "move the section.", systemImage: "viewfinder.trianglebadge.exclamationmark")
                            .font(.caption).foregroundStyle(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }

                if let error = model.layoutError {
                    Text(error).font(.caption).foregroundStyle(.red)
                }

                RemeasureButton()
                    .font(.footnote)

                HStack(spacing: 10) {
                    Button {
                        model.undoLastTap()
                    } label: {
                        Label(isLiningUp ? "Cancel" : "Undo",
                              systemImage: isLiningUp ? "xmark" : "arrow.uturn.backward")
                            .frame(maxWidth: .infinity).padding(.vertical, 12)
                    }
                    .background(.white.opacity(0.14), in: RoundedRectangle(cornerRadius: 12))

                    PrimaryButton(title: "Settings", systemImage: "slider.horizontal.3",
                                  enabled: model.layout != nil) {
                        model.go(to: .settings)
                    }
                }
            }
        }
    }

    /// The way to the map, and once a section has come from it, how far it can
    /// be trusted and the means of lining it up.
    @ViewBuilder private var mapStatus: some View {
        if let section = model.mapSection {
            VStack(alignment: .leading, spacing: 8) {
                Label(mapSummary(section), systemImage: "map")
                    .font(.caption)
                    .foregroundStyle((section.remainingUncertaintyM ?? 0) > 3 ? .orange : .green)
                    .fixedSize(horizontal: false, vertical: true)
                HStack(spacing: 14) {
                    liningUpButton("Near end", near: true, done: section.startPin != nil)
                    liningUpButton("Far end", near: false, done: section.endSighting != nil)
                    if section.startPin != nil || section.endSighting != nil {
                        Button("Reset") { model.resetLiningUp() }
                    }
                    Spacer()
                    Button { showingMap = true } label: { Label("Map", systemImage: "map") }
                }
                .font(.caption.weight(.semibold))
            }
        } else if !isLiningUp {
            Button { showingMap = true } label: {
                Label(model.sectionEnd == nil
                      ? "Banks too far to tap? Pick the section on a map"
                      : "Pick the section on a map instead",
                      systemImage: "map")
            }
            .font(.footnote.weight(.semibold))
        }
    }

    private func liningUpButton(_ title: String, near: Bool, done: Bool) -> some View {
        let active = model.pickTarget == (near ? .alignStart : .alignEnd)
        return Button { model.beginLiningUp(near: near) } label: {
            Label(title, systemImage: done ? "checkmark.circle.fill" : "scope")
        }
        .foregroundStyle(active ? Color.yellow : (done ? Color.green : Color.accentColor))
    }

    private func mapSummary(_ section: MapSection) -> String {
        let placement = section.placement
        var parts = ["Section from the map: \(decimals(placement.lengthM, 1)) m."]
        if section.startPin != nil {
            parts.append("Near end lined up (moved \(decimals(placement.startShiftM, 1)) m).")
        }
        if section.endSighting != nil {
            parts.append("Far end sighted (turned \(decimals(abs(placement.turnDegrees), 1))°).")
        }
        if let uncertainty = section.remainingUncertaintyM {
            parts.append("It may be out by up to about \(decimals(uncertainty, 0)) m: if the red "
                + "line does not cross where you picked it, line up its ends.")
        }
        return parts.joined(separator: " ")
    }

    /// Where the automatic water outline has got, and what to do about it.
    ///
    /// The outline is found from a second or so of frames after the downstream
    /// tap -- the water is what moves once the phone's own motion is taken out
    /// -- and it is the user's to accept: it is drawn on the feed, and a tap
    /// replaces it with one of their own.
    @ViewBuilder private var waterOutlineStatus: some View {
        switch model.waterDetection {
        case .idle:
            EmptyView()
        case .looking:
            HStack(spacing: 8) {
                ProgressView()
                Text("Looking for the water: hold the phone still on the section…")
                    .font(.caption)
            }
        case .found(let weak, let message):
            Label(weak
                  ? "Water outlined, but check it: \(message)."
                  : "Water outlined automatically (blue). It should cover the moving water "
                    + "near you, not the bank; tap around the water to draw your own instead.",
                  systemImage: weak ? "exclamationmark.triangle" : "wand.and.stars")
                .font(.caption).foregroundStyle(weak ? .orange : .green)
                .fixedSize(horizontal: false, vertical: true)
        case .notFound(let message):
            Label("Could not find the water automatically: \(message). Tap around it "
                + "yourself, or carry on without an outline.", systemImage: "info.circle")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        }

        if model.flowLooksReversed {
            VStack(alignment: .leading, spacing: 6) {
                Label("The water seems to flow toward the other side of the section from your "
                    + "downstream point.", systemImage: "arrow.left.arrow.right")
                    .font(.caption).foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
                Button("Move the downstream point across") { model.moveDownstreamAcross() }
                    .font(.caption.weight(.semibold))
            }
        }

        Button {
            model.detectWater()
        } label: {
            Label("Find the water again", systemImage: "wand.and.stars")
        }
        .font(.footnote)
        .disabled(model.waterDetection == .looking)
    }

    /// The far-field scale warning, shown while it can still be acted on.
    ///
    /// The term is `2 * eps * R / h` -- see `RiveloKit.Uncertainty` -- so it is
    /// governed by range over camera height and the fix is physical. Saying it
    /// here, before recording, is worth more than reporting it afterwards.
    private func scaleNote(layout: SectionLayout) -> some View {
        let worst = layout.searchLines.map {
            relativeScaleUncertainty(rangeM: $0.rangeM,
                                     cameraHeightM: layout.cameraHeightM,
                                     settings: model.survey.scale)
        }.max() ?? 0
        let threshold = model.survey.quality.maxRelativeScaleUncertainty
        return Group {
            if worst > threshold {
                Label("Scale at the far side is uncertain to about \(percent(worst)). "
                    + "Raising the camera is the only thing that helps much -- this term "
                    + "scales with range ÷ height.",
                      systemImage: "arrow.up.circle")
                    .font(.caption).foregroundStyle(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                Label("Scale uncertainty across the section: up to \(percent(worst)).",
                      systemImage: "checkmark.circle")
                    .font(.caption).foregroundStyle(.green)
            }
        }
    }

    private struct Metric: View {
        let label: String
        let value: String

        var body: some View {
            VStack(alignment: .leading, spacing: 1) {
                Text(label).font(.caption2).foregroundStyle(.secondary)
                Text(value).font(.callout.monospacedDigit().weight(.semibold))
            }
        }
    }
}