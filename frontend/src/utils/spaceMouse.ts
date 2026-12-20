// Minimal WebHID type declarations (avoids adding @types/w3c-web-hid)
interface HIDDeviceFilterLike {
  vendorId?: number;
  productId?: number;
  usagePage?: number;
  usage?: number;
}

interface HIDInputReportEventLike extends Event {
  reportId: number;
  data: DataView;
}

interface HIDConnectionEventLike extends Event {
  device: HIDDeviceLike;
}

interface HIDDeviceLike {
  opened: boolean;
  vendorId: number;
  productId: number;
  productName: string;
  open(): Promise<void>;
  close(): Promise<void>;
  addEventListener(
    type: "inputreport",
    listener: (ev: HIDInputReportEventLike) => void
  ): void;
  removeEventListener(
    type: "inputreport",
    listener: (ev: HIDInputReportEventLike) => void
  ): void;
}

interface HIDLike {
  getDevices(): Promise<HIDDeviceLike[]>;
  requestDevice(options: { filters: HIDDeviceFilterLike[] }): Promise<HIDDeviceLike[]>;
  addEventListener(
    type: "disconnect",
    listener: (ev: HIDConnectionEventLike) => void
  ): void;
  removeEventListener(
    type: "disconnect",
    listener: (ev: HIDConnectionEventLike) => void
  ): void;
}

interface NavigatorWithHID extends Navigator {
  hid?: HIDLike;
}

export interface SpaceMouseAxes {
  tx: number;
  ty: number;
  tz: number;
  rx: number;
  ry: number;
  rz: number;
}

export interface SpaceMouseStatus {
  connected: boolean;
  mode: "none" | "webhid" | "gamepad";
  deviceName: string;
}

export interface SpaceMouseOptions {
  onStatusChange?: (status: SpaceMouseStatus) => void;
  onFitView?: () => void;
  onResetPivot?: () => void;
}

// 3Dconnexion (0x256f) and legacy Logitech SpaceNavigator/Pilot/Explorer (0x046d)
const SPACEMOUSE_FILTERS: HIDDeviceFilterLike[] = [
  { vendorId: 0x256f },
  { vendorId: 0x046d },
];

const GAMEPAD_ID_RE = /3dconnexion|spacemouse|spacenavigator|spacepilot|spaceexplorer/i;
const HID_SCALE = 350.0;
const HID_DEADZONE = 0.04;
const GAMEPAD_DEADZONE = 0.06;

function clamp(v: number, min: number, max: number): number {
  return Math.max(min, Math.min(max, v));
}

function applyDeadzone(v: number, deadzone: number): number {
  if (Math.abs(v) < deadzone) return 0;
  return v;
}

export class SpaceMouseController {
  private hidDevice: HIDDeviceLike | null = null;
  private hidAxes: SpaceMouseAxes = { tx: 0, ty: 0, tz: 0, rx: 0, ry: 0, rz: 0 };
  private prevButtons = 0;
  private gamepadName = "";
  private status: SpaceMouseStatus = { connected: false, mode: "none", deviceName: "" };
  private readonly onStatusChange?: (status: SpaceMouseStatus) => void;
  private readonly onFitView?: () => void;
  private readonly onResetPivot?: () => void;
  private disposed = false;

  private readonly handleInputReport = (ev: HIDInputReportEventLike) => {
    const { reportId, data } = ev;
    if (reportId === 1 && data.byteLength >= 12) {
      // Combined 6-DOF report (SpaceMouse Wireless / Universal Receiver)
      this.hidAxes.tx = clamp(data.getInt16(0, true) / HID_SCALE, -1, 1);
      this.hidAxes.ty = clamp(data.getInt16(2, true) / HID_SCALE, -1, 1);
      this.hidAxes.tz = clamp(data.getInt16(4, true) / HID_SCALE, -1, 1);
      this.hidAxes.rx = clamp(data.getInt16(6, true) / HID_SCALE, -1, 1);
      this.hidAxes.ry = clamp(data.getInt16(8, true) / HID_SCALE, -1, 1);
      this.hidAxes.rz = clamp(data.getInt16(10, true) / HID_SCALE, -1, 1);
    } else if (reportId === 1 && data.byteLength >= 6) {
      // Separate translation report
      this.hidAxes.tx = clamp(data.getInt16(0, true) / HID_SCALE, -1, 1);
      this.hidAxes.ty = clamp(data.getInt16(2, true) / HID_SCALE, -1, 1);
      this.hidAxes.tz = clamp(data.getInt16(4, true) / HID_SCALE, -1, 1);
    } else if (reportId === 2 && data.byteLength >= 6) {
      // Separate rotation report
      this.hidAxes.rx = clamp(data.getInt16(0, true) / HID_SCALE, -1, 1);
      this.hidAxes.ry = clamp(data.getInt16(2, true) / HID_SCALE, -1, 1);
      this.hidAxes.rz = clamp(data.getInt16(4, true) / HID_SCALE, -1, 1);
    } else if (reportId === 3 && data.byteLength >= 1) {
      // Buttons bitmask: rising edge on bit 0 triggers Zoom Fit, bit 1 resets pivot
      const mask = data.getUint8(0);
      const risingBtn0 = (mask & 0x01) !== 0 && (this.prevButtons & 0x01) === 0;
      const risingBtn1 = (mask & 0x02) !== 0 && (this.prevButtons & 0x02) === 0;
      this.prevButtons = mask;
      if (risingBtn0 && this.onFitView) {
        this.onFitView();
      }
      if (risingBtn1 && this.onResetPivot) {
        this.onResetPivot();
      }
    }
  };

  private readonly handleHidDisconnect = (ev: HIDConnectionEventLike) => {
    if (this.hidDevice && ev.device === this.hidDevice) {
      this.cleanupHidDevice();
      this.updateStatus({ connected: false, mode: "none", deviceName: "" });
    }
  };

  constructor(options: SpaceMouseOptions = {}) {
    this.onStatusChange = options.onStatusChange;
    this.onFitView = options.onFitView;
    this.onResetPivot = options.onResetPivot;

    const hid = this.getHid();
    if (hid) {
      hid.addEventListener("disconnect", this.handleHidDisconnect);
      void this.autoReconnect();
    }
  }

  private getHid(): HIDLike | undefined {
    if (typeof navigator === "undefined") return undefined;
    return (navigator as NavigatorWithHID).hid;
  }

  isHidSupported(): boolean {
    return Boolean(this.getHid());
  }

  getStatus(): SpaceMouseStatus {
    return this.status;
  }

  private updateStatus(next: SpaceMouseStatus): void {
    if (
      this.status.connected === next.connected &&
      this.status.mode === next.mode &&
      this.status.deviceName === next.deviceName
    ) {
      return;
    }
    this.status = next;
    if (this.onStatusChange && !this.disposed) {
      this.onStatusChange(next);
    }
  }

  private zeroAxes(): void {
    this.hidAxes.tx = 0;
    this.hidAxes.ty = 0;
    this.hidAxes.tz = 0;
    this.hidAxes.rx = 0;
    this.hidAxes.ry = 0;
    this.hidAxes.rz = 0;
    this.prevButtons = 0;
  }

  private cleanupHidDevice(): void {
    if (this.hidDevice) {
      this.hidDevice.removeEventListener("inputreport", this.handleInputReport);
      this.hidDevice = null;
    }
    this.zeroAxes();
  }

  private async openDevice(device: HIDDeviceLike): Promise<boolean> {
    if (!device.opened) {
      await device.open();
    }
    if (this.disposed) return false;
    this.cleanupHidDevice();
    this.hidDevice = device;
    device.addEventListener("inputreport", this.handleInputReport);
    this.updateStatus({
      connected: true,
      mode: "webhid",
      deviceName: device.productName || "3Dconnexion SpaceMouse",
    });
    return true;
  }

  private async autoReconnect(): Promise<void> {
    const hid = this.getHid();
    if (!hid || this.disposed) return;
    try {
      const devices = await hid.getDevices();
      const match = devices.find(
        (d) => d.vendorId === 0x256f || d.vendorId === 0x046d
      );
      if (match && !this.disposed) {
        await this.openDevice(match);
      }
    } catch {
      // Ignore silent auto-reconnect errors
    }
  }

  async connect(): Promise<boolean> {
    const hid = this.getHid();
    if (!hid) return false;
    const devices = await hid.requestDevice({ filters: SPACEMOUSE_FILTERS });
    if (!devices || devices.length === 0) return false;
    return this.openDevice(devices[0]);
  }

  async disconnect(): Promise<void> {
    const dev = this.hidDevice;
    this.cleanupHidDevice();
    if (dev && dev.opened) {
      try {
        await dev.close();
      } catch {
        // Ignore close errors
      }
    }
    this.updateStatus({ connected: false, mode: "none", deviceName: "" });
  }

  pollAxes(): SpaceMouseAxes {
    if (this.hidDevice) {
      return {
        tx: applyDeadzone(this.hidAxes.tx, HID_DEADZONE),
        ty: applyDeadzone(this.hidAxes.ty, HID_DEADZONE),
        tz: applyDeadzone(this.hidAxes.tz, HID_DEADZONE),
        rx: applyDeadzone(this.hidAxes.rx, HID_DEADZONE),
        ry: applyDeadzone(this.hidAxes.ry, HID_DEADZONE),
        rz: applyDeadzone(this.hidAxes.rz, HID_DEADZONE),
      };
    }

    // Fallback: Gamepad API
    if (typeof navigator !== "undefined" && typeof navigator.getGamepads === "function") {
      const pads = navigator.getGamepads();
      let found: Gamepad | null = null;
      for (let i = 0; i < pads.length; i++) {
        const gp = pads[i];
        if (gp && gp.connected && GAMEPAD_ID_RE.test(gp.id)) {
          found = gp;
          break;
        }
      }
      if (found) {
        if (this.status.mode !== "gamepad" || this.gamepadName !== found.id) {
          this.gamepadName = found.id;
          this.updateStatus({
            connected: true,
            mode: "gamepad",
            deviceName: found.id,
          });
        }
        return {
          tx: applyDeadzone(found.axes[0] ?? 0, GAMEPAD_DEADZONE),
          ty: applyDeadzone(found.axes[1] ?? 0, GAMEPAD_DEADZONE),
          tz: applyDeadzone(found.axes[2] ?? 0, GAMEPAD_DEADZONE),
          rx: applyDeadzone(found.axes[3] ?? 0, GAMEPAD_DEADZONE),
          ry: applyDeadzone(found.axes[4] ?? 0, GAMEPAD_DEADZONE),
          rz: applyDeadzone(found.axes[5] ?? 0, GAMEPAD_DEADZONE),
        };
      }
      if (this.status.mode === "gamepad") {
        this.gamepadName = "";
        this.updateStatus({ connected: false, mode: "none", deviceName: "" });
      }
    }

    return { tx: 0, ty: 0, tz: 0, rx: 0, ry: 0, rz: 0 };
  }

  dispose(): void {
    this.disposed = true;
    const hid = this.getHid();
    if (hid) {
      hid.removeEventListener("disconnect", this.handleHidDisconnect);
    }
    this.cleanupHidDevice();
  }
}
