export type FuelType = "benzine" | "nafta";

export type ReportCode = "a" | "q" | "e";

export type ReportStatus = "available" | "queue" | "empty";

export type DisplayStatus = ReportStatus | "unknown";

export interface CompactReport {
  s: ReportCode;
  t: string; // ISO timestamp
  u: string; // Firebase uid
}

export interface LiveStationEntry {
  benzine?: CompactReport[];
  nafta?: CompactReport[];
}

export type LiveCityDoc = Record<string, LiveStationEntry>;

export interface Station {
  id: string;
  name: string;
  amharicName?: string;
  brand: string;
  subCity?: string;
  landmark?: string;
  lat: number;
  lng: number;
}

export interface PendingStation {
  id: string;
  name: string;
  brand: string;
  lat: number;
  lng: number;
  addedBy: string;
  confirmedBy: string[];
  /** Users who reported this pending station as wrong or nonexistent. */
  flaggedBy: string[];
  /** Set by an admin; makes the station live without waiting for 3 confirmations. */
  approved: boolean;
  createdAt: string;
}

export interface ComputedStatus {
  status: DisplayStatus;
  conflict: boolean;
  faded: boolean;
  newestReportAt: string | null;
  reportCount: number;
  counts: Record<ReportCode, number>;
  confirmRatio: number;
}

export interface AddisHub {
  id: string;
  name: string;
  subLabel: string;
  lat: number;
  lng: number;
}

export interface AdminReportRow {
  id: string;
  stationId: string;
  fuel: FuelType;
  status: ReportStatus;
  uid: string;
  createdAt: string;
}

export type QueueCondition = "none" | "short" | "medium" | "long" | "unknown";

export interface StationFuelMeta {
  availability: "available" | "unavailable" | "unknown";
  queueStatus: QueueCondition;
  queueLength: number | null;
  waitingMinutes: number | null;
  confidenceScore: number | null;
  hasConflictingReports: boolean;
  lastReportedAt: string | null;
  queueUpdatedAt: string | null;
}

export interface ReportSubmissionInput {
  availability?: "available" | "unavailable" | null;
  queueStatus?: "none" | "short" | "medium" | "long" | null;
  queueLength?: number | null;
  waitingMinutes?: number | null;
}

