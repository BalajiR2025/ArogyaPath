import type { ComponentProps } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  FileText,
  Info,
  MapPin,
  Mic,
  Phone,
  Stethoscope,
  Volume2,
  WifiOff,
} from "lucide-react";

type LucideProps = ComponentProps<typeof AlertTriangle>;

export function AlertIcon(props: LucideProps) {
  return <AlertTriangle aria-hidden="true" {...props} />;
}

export function PhoneIcon(props: LucideProps) {
  return <Phone aria-hidden="true" {...props} />;
}

export function StethoscopeIcon(props: LucideProps) {
  return <Stethoscope aria-hidden="true" {...props} />;
}

export function DocumentIcon(props: LucideProps) {
  return <FileText aria-hidden="true" {...props} />;
}

export function MicIcon(props: LucideProps) {
  return <Mic aria-hidden="true" {...props} />;
}

export function SpeakerIcon(props: LucideProps) {
  return <Volume2 aria-hidden="true" {...props} />;
}

export function MapPinIcon(props: LucideProps) {
  return <MapPin aria-hidden="true" {...props} />;
}

export function CheckCircleIcon(props: LucideProps) {
  return <CheckCircle2 aria-hidden="true" {...props} />;
}

export function InfoIcon(props: LucideProps) {
  return <Info aria-hidden="true" {...props} />;
}

export function WifiOffIcon(props: LucideProps) {
  return <WifiOff aria-hidden="true" {...props} />;
}
