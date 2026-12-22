// Tipos mínimos del lector de referencia del contrato (lector.mjs), para usarlo desde las pruebas en TypeScript.
// Las respuestas se dejan como `any` a propósito: las pruebas las rompen a mano para ver qué hace la página.
/* eslint-disable @typescript-eslint/no-explicit-any */
export interface Cfg { proyecto: string; estado: string | null; ordenes: { orden: string; version: string }[] }
export const ORDEN_FIJO: string[]
export function ordenesDeclaradas(carpetaContratos: string): { orden: string; version: string }[]
export function salud(cfg: Cfg, version: string): any
export function proyecto(cfg: Cfg): Promise<any>
export function conjunto(cfg: Cfg, id: string, mallas: Map<string, string>): Promise<any>
export function recibosDe(cfg: Cfg, id: string, dados: Set<string>): Promise<any>
export function recibo(cfg: Cfg, id: string): Promise<any>
export function simulacionesDe(cfg: Cfg, id: string, datos: Map<string, string> | null): Promise<any>
