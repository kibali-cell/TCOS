/** The twelve institutional modules. A module without a `to` is not built yet and says so
 *  plainly instead of showing a fake screen. Child profiles and social welfare are built
 *  (Slice 13). */
import {
  Baby,
  Boxes,
  Building2,
  ChartColumnBig,
  GraduationCap,
  HandHeart,
  HeartHandshake,
  Stethoscope,
  ShoppingCart,
  Users,
  Wallet,
  FolderKanban,
  type LucideIcon,
} from 'lucide-react'

export interface ModuleInfo {
  slug: string
  name: string
  /** The backend permission module that controls whether this entry is shown. */
  permission: string
  /** Where the entry goes once the module is built. Unbuilt modules use /modules/:slug. */
  to?: string
}

export const MODULES: readonly ModuleInfo[] = [
  { slug: 'administration', permission: 'administration', name: 'Institutional Administration' },
  {
    slug: 'social-welfare',
    permission: 'social_welfare',
    to: '/welfare',
    name: 'Social Welfare Management',
  },
  {
    slug: 'child-profiles',
    permission: 'children',
    to: '/children',
    name: 'Child Profile Management',
  },
  { slug: 'education', permission: 'education', to: '/education', name: 'Education Management' },
  { slug: 'medical', permission: 'medical', to: '/medical', name: 'Medical Management' },
  { slug: 'finance', permission: 'finance', to: '/finance', name: 'Financial Management' },
  { slug: 'projects', permission: 'projects', to: '/projects', name: 'Project Management' },
  { slug: 'human-resources', permission: 'hr', to: '/hr', name: 'Human Resources' },
  { slug: 'procurement', permission: 'procurement', to: '/procurement', name: 'Procurement' },
  { slug: 'stores', permission: 'stores', to: '/stores', name: 'Stores and Inventory' },
  { slug: 'donors', permission: 'donors', to: '/donors', name: 'Donor Management' },
  { slug: 'reports', permission: 'reports', name: 'Reports and Analytics' },
]

export const MODULE_ICONS: Record<string, LucideIcon> = {
  administration: Building2,
  'social-welfare': HeartHandshake,
  'child-profiles': Baby,
  education: GraduationCap,
  medical: Stethoscope,
  finance: Wallet,
  projects: FolderKanban,
  'human-resources': Users,
  procurement: ShoppingCart,
  stores: Boxes,
  donors: HandHeart,
  reports: ChartColumnBig,
}
