export function linkedRecord(prefix) {
  const code = new URL(window.location.href).searchParams.get('record') || '';
  return new RegExp(`^${prefix}-[0-9]{6,}$`).test(code) ? code : '';
}
const fields = {
  pickup_address: 'Điểm lấy hàng', delivery_address: 'Điểm giao hàng', cargo_description: 'Hàng hóa', cargo_weight_kg: 'Khối lượng (kg)', planned_pickup_at: 'Giờ lấy hàng', committed_end: 'Hạn giao hàng', vehicle_type: 'Loại xe', min_capacity_kg: 'Tải trọng tối thiểu (kg)', requested_start: 'Bắt đầu thuê', requested_end: 'Kết thúc thuê', pickup_from_warehouse: 'Lấy hàng từ kho', purpose: 'Mục đích thuê', expected_in_at: 'Dự kiến nhập kho', expected_out_at: 'Dự kiến xuất kho',
};
const services = { TRANSPORT: 'vận chuyển hàng hóa', RENTAL: 'thuê xe tải', WAREHOUSE: 'kho trung chuyển' };
export function requestContext(record) {
  const contact = record.initial_contact || {};
  const service = record.service_data || {};
  const content = [`Khách yêu cầu dịch vụ ${services[record.service_type] || record.service_type}.`];
  for (const [key, label] of Object.entries(fields)) {
    const value = service[key];
    if (value !== undefined && value !== null && value !== '') content.push(`${label}: ${value}.`);
  }
  for (const line of service.lines || []) content.push(`Dòng hàng: ${line.item_code} - ${line.item_name}; số lượng: ${line.expected_qty} ${line.unit_code}.`);
  return { request_code: record.code, name: contact.company || contact.name || '', contact_name: contact.contact_name || contact.name || '', phone: contact.phone || '', email: contact.email || '', message: content.join('\n') };
}
