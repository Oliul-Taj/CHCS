export type UserRole = "patient" | "doctor" | "hospital_admin" | "pharmacy" | "regulator";

export interface AuthUser {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  tenant_id?: string | null;
  profile_id?: string | null;
  uhid?: string | null;
  mfa_enabled?: boolean;
}

export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: AuthUser;
}

export interface RefreshResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface SandboxAccount {
  role: UserRole;
  email: string;
  name: string;
  uhid?: string;
}

export interface SandboxAccountsResponse {
  note: string;
  password_hint: string;
  accounts: SandboxAccount[];
}

export interface OverviewStats {
  patients: number;
  doctors: number;
  facilities: number;
  pharmacies: number;
  encounters: number;
  prescriptions: number;
  dispense_events: number;
  audit_events: number;
  outbreak_clusters: number;
  encryption_standard: string;
  interop_standard: string;
  compliance: string;
}

export interface PatientSummary {
  id: string;
  uhid: string;
  full_name: string;
  date_of_birth: string;
  gender: string;
  blood_group: string;
  division: string;
  district: string;
  identity_type: string;
  identity_display: string;
  phone: string;
  address: string;
  allergies: string[];
  chronic_conditions: string[];
  encrypted_at_rest: boolean;
  has_active_consent?: boolean;
}

export interface EncounterRecord {
  id: string;
  doctor: string;
  chief_complaint: string;
  icd10_code: string;
  diagnosis_summary: string;
  soap_subjective: string;
  soap_objective: string;
  soap_assessment: string;
  soap_plan: string;
  vitals: Record<string, string | number>;
  created_at: string | null;
}

export interface PrescriptionItemRecord {
  id: string;
  generic_name: string;
  brand_name: string;
  strength: string;
  dosage_instruction: string;
  duration_days?: number;
  quantity_prescribed: number;
  quantity_dispensed: number;
  remaining_qty?: number;
  unit_price_bdt?: number;
}

export interface SafetyWarning {
  type: string;
  severity: string;
  drugs: string;
  message: string;
}

export interface PrescriptionRecord {
  id: string;
  rx_number: string;
  doctor: string;
  status: string;
  qr_signature: string;
  safety_warnings: SafetyWarning[];
  valid_until: string | null;
  created_at: string | null;
  items: PrescriptionItemRecord[];
}

export interface LabOrderRecord {
  id: string;
  test_name: string;
  loinc_code: string;
  status: string;
  result_value: string;
  result_unit: string;
  reference_range: string;
  created_at: string | null;
}

export interface OCRExtractedData {
  engine?: string;
  simulated?: boolean;
  mode?: string;
  warning?: string;
  confidence?: number;
  document_type?: string;
  extracted_fields?: Record<string, unknown>;
}

export interface OCRDocumentRecord {
  id: string;
  patient_id?: string;
  filename: string;
  document_type: string;
  status: string;
  confidence_score: number;
  extracted: OCRExtractedData;
  created_at: string | null;
}

export interface PatientTimelineResponse {
  patient: PatientSummary;
  encounters: EncounterRecord[];
  prescriptions: PrescriptionRecord[];
  lab_orders: LabOrderRecord[];
  ocr_documents: OCRDocumentRecord[];
}

export interface ConsentRecord {
  id: string;
  patient_id: string;
  granted_to_role: string;
  granted_to_user_id?: string | null;
  granted_to_tenant_id?: string | null;
  scope: string;
  purpose: string;
  status: string;
  otp_code?: string | null;
  sms_fallback_text?: string | null;
  qr_token?: string;
  expires_at: string | null;
  created_at: string | null;
}

export interface DrugCatalogItem {
  id: string;
  dgda_code: string;
  generic_name: string;
  brand_name: string;
  drug_class: string;
  strength: string;
  dosage_form: string;
  unit_price_bdt: number;
  manufacturer: string;
}

export interface ICD10Item {
  code: string;
  description: string;
  category: string;
}

export interface RxDraftItem {
  dgda_code?: string;
  generic_name: string;
  brand_name: string;
  strength: string;
  dosage_instruction: string;
  duration_days: number;
  quantity_prescribed: number;
  unit_price_bdt: number;
}

export interface EncounterCreateResponse {
  encounter_id: string;
  patient_id: string;
  safety_warnings: SafetyWarning[];
  prescription: {
    id: string;
    rx_number: string;
    qr_signature: string;
    valid_until: string;
    status: string;
  } | null;
}

export interface SiloedPrescription {
  prescription_id: string;
  rx_number: string;
  patient_uhid: string;
  status: string;
  valid_until: string | null;
  privacy_notice: string;
  items: PrescriptionItemRecord[];
}

export interface InventoryItem {
  id: string;
  generic_name: string;
  strength: string;
  stock_qty: number;
  reorder_level: number;
  unit_price_bdt: number;
  low_stock: boolean;
}

export interface DispenseReceipt {
  receipt_number: string;
  pharmacy: string;
  dgda_license: string;
  rx_number: string;
  rx_status: string;
  items: Array<{
    generic_name: string;
    strength: string;
    quantity: number;
    unit_price_bdt: number;
    line_total_bdt: number;
  }>;
  subtotal_bdt: number;
  vat_5pct_bdt: number;
  total_bdt: number;
  timestamp: string;
}

export interface FacilityAuditSummary {
  composite_score: number;
  grade: string;
  avg_wait_minutes: number;
  infection_control_score: number;
  prescription_completeness_pct: number;
  pdpa_consent_coverage_pct: number;
  license_valid: boolean;
  notes: string;
  created_at: string | null;
}

export interface FacilityRecord {
  id: string;
  code: string;
  name: string;
  name_bn: string;
  facility_type: string;
  license_number: string;
  license_verified: boolean;
  division: string;
  district: string;
  lat: number;
  lon: number;
  plan_tier: string;
  daily_patient_capacity: number;
  latest_audit: FacilityAuditSummary | null;
}

export interface AuditSubmitResponse {
  id: string;
  facility: string;
  composite_score: number;
  grade: string;
}

export interface OutbreakRecord {
  id: string;
  district: string;
  division: string;
  disease: string;
  icd10_code: string;
  case_count: number;
  severity: "low" | "moderate" | "high" | "critical";
  lat: number;
  lon: number;
  reported_at?: string | null;
}

export interface AuditEventRecord {
  seq: number;
  timestamp: string;
  actor_id: string | null;
  actor_role: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  metadata: Record<string, unknown>;
  prev_hash: string;
  event_hash: string;
}

export interface AuditVerifyResponse {
  valid: boolean;
  checked_events: number;
  head_hash?: string;
  broken_at_seq: number | null;
  reason: string | null;
}

export interface FhirCapabilityStatement {
  resourceType: string;
  fhirVersion: string;
  rest?: Array<{
    resource?: Array<{ type: string }>;
  }>;
}
