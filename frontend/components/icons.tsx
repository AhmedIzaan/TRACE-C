import {
  ArrowDown as LArrowDown, ArrowLeft as LArrowLeft, ArrowRight as LArrowRight, ArrowUp as LArrowUp, Building2, Check, ChevronDown as LChevronDown, ChevronRight as LChevronRight,
  ChartColumn, CircleCheck, CircleDashed, CircleDot, CircleUser, CircleX, ClipboardCheck, Download as LDownload, Ellipsis, ExternalLink, FileText, Flag as LFlag, Info, LoaderCircle,
  LockOpen, LogOut, Menu as LMenu, MessageSquare, Minus, Pencil, Play as LPlay, Plus, RefreshCw, Search as LSearch, Settings as LSettings, Trash2, TriangleAlert, Upload as LUpload,
  UserPlus, Users, X,
  Clock, Expand, FileCheck2, Files, GitCompare, History, Keyboard as LKeyboard, FolderOpen, LayoutDashboard, Library, Link2, Mail, Maximize2, MessageSquarePlus, Minimize2, NotebookPen, ScanSearch, Table as LTable, ZoomIn as LZoomIn, ZoomOut as LZoomOut,
  type LucideProps,
} from "lucide-react";
import type { ComponentType } from "react";

/** The one icon set: thin-line outline icons (Lucide), as the design system asks for line icons. Each keeps the name the code already used, a default size of 16 and one stroke weight, and takes its
 * colour from the text colour (`color` in CSS), so a status icon is coloured by setting `color` on it or its parent. */
export type Icon = ComponentType<LucideProps>;
const make = (Glyph: Icon): Icon => function TraceIcon({ size = 16, strokeWidth = 1.75, ...rest }: LucideProps) {
  return <Glyph size={size} strokeWidth={strokeWidth} {...rest} />;
};

export const Add = make(Plus);
export const Analytics = make(ChartColumn);
export const ArrowDown = make(LArrowDown);
export const ArrowLeft = make(LArrowLeft);
export const ArrowRight = make(LArrowRight);
export const ArrowUp = make(LArrowUp);
export const Building = make(Building2);
export const Chat = make(MessageSquare);
export const Checkmark = make(Check);
export const CheckmarkFilled = make(CircleCheck);
export const CheckmarkOutline = make(CircleCheck);
export const ChevronDown = make(LChevronDown);
export const ChevronRight = make(LChevronRight);
export const CircleDash = make(CircleDashed);
export const Close = make(X);
export const Document = make(FileText);
export const Download = make(LDownload);
export const Edit = make(Pencil);
export const Email = make(Mail);
export const ErrorFilled = make(CircleX);
export const Flag = make(LFlag);
export const FlagFilled = make(LFlag);
export const Incomplete = make(CircleDot);
export const InformationFilled = make(Info);
export const InProgress = make(LoaderCircle);
export const Launch = make(ExternalLink);
export const Logout = make(LogOut);
export const Menu = make(LMenu);
export const OverflowMenuHorizontal = make(Ellipsis);
export const Play = make(LPlay);
export const Renew = make(RefreshCw);
export const Search = make(LSearch);
export const Settings = make(LSettings);
export const Subtract = make(Minus);
export const Task = make(ClipboardCheck);
export const TrashCan = make(Trash2);
export const Unlocked = make(LockOpen);
export const Upload = make(LUpload);
export const UserAvatar = make(CircleUser);
export const UserFollow = make(UserPlus);
export const UserMultiple = make(Users);
export const WarningAltFilled = make(TriangleAlert);
export const AddComment = make(MessageSquarePlus);
export const Catalog = make(Library);
export const Compare = make(GitCompare);
export const Dashboard = make(LayoutDashboard);
export const Folder = make(FolderOpen);
export const DocumentMultiple_01 = make(Files);
export const Keyboard = make(LKeyboard);
export const Link = make(Link2);
export const Maximize = make(Maximize2);
export const Minimize = make(Minimize2);
export const Notebook = make(NotebookPen);
export const Table = make(LTable);
export const TaskApproved = make(FileCheck2);
export const Time = make(Clock);
export const Version = make(History);
export const WarningAlt = make(TriangleAlert);
export const ZoomArea = make(ScanSearch);
export const ZoomFit = make(Expand);
export const ZoomIn = make(LZoomIn);
export const ZoomOut = make(LZoomOut);
