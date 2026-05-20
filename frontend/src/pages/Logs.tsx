import React, { useState, useEffect } from 'react';
import {
  Card,
  Table,
  Tag,
  Button,
  Space,
  Descriptions,
  Modal,
  message,
  Badge,
} from 'antd';
import { ReloadOutlined, EyeOutlined } from '@ant-design/icons';
import type { ColumnsType } from 'antd/es/table';
import dayjs from 'dayjs';
import { api } from '../services/api';
import type { PushLog } from '../types';

const ALERT_LEVEL_MAP = {
  critical: { label: '已过期', color: 'red' },
  urgent: { label: '紧急', color: 'orange' },
  warning: { label: '警告', color: 'gold' },
  notice: { label: '注意', color: 'blue' },
  ok: { label: '正常', color: 'green' },
};

function Logs(): React.ReactElement {
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<PushLog[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [detailVisible, setDetailVisible] = useState(false);
  const [selectedRecord, setSelectedRecord] = useState<PushLog | null>(null);

  const fetchData = async () => {
    setLoading(true);
    try {
      const response = await api.getPushLogs({
        limit: pageSize,
        offset: (page - 1) * pageSize,
      });
      setData(response.items);
      setTotal(response.total);
    } catch (error) {
      message.error(`获取数据失败: ${error instanceof Error ? error.message : '未知错误'}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, [page, pageSize]);

  const showDetail = (record: PushLog) => {
    setSelectedRecord(record);
    setDetailVisible(true);
  };

  const columns: ColumnsType<PushLog> = [
    {
      title: '推送时间',
      dataIndex: 'push_time',
      key: 'push_time',
      width: 180,
      render: (time: string) => dayjs(time).format('YYYY-MM-DD HH:mm:ss'),
      sorter: (a, b) => dayjs(a.push_time).unix() - dayjs(b.push_time).unix(),
    },
    {
      title: '推送状态',
      dataIndex: 'success',
      key: 'success',
      width: 100,
      render: (success: boolean) => (
        <Badge status={success ? 'success' : 'error'} text={success ? '成功' : '失败'} />
      ),
      filters: [
        { text: '成功', value: true },
        { text: '失败', value: false },
      ],
      onFilter: (value, record) => record.success === value,
    },
    {
      title: '总检测项',
      dataIndex: 'total_items',
      key: 'total_items',
      width: 100,
      align: 'right' as const,
    },
    {
      title: '推送项数',
      dataIndex: 'pushed_items',
      key: 'pushed_items',
      width: 100,
      align: 'right' as const,
    },
    {
      title: '最低推送级别',
      dataIndex: 'min_level',
      key: 'min_level',
      width: 120,
      render: (level: string) => {
        const info = ALERT_LEVEL_MAP[level as keyof typeof ALERT_LEVEL_MAP];
        return <Tag color={info?.color}>{info?.label || level}</Tag>;
      },
    },
    {
      title: '错误信息',
      dataIndex: 'error_message',
      key: 'error_message',
      ellipsis: true,
      render: (msg: string | null) =>
        msg ? <span style={{ color: '#cf1322' }}>{msg}</span> : '-',
    },
    {
      title: '操作',
      key: 'action',
      width: 100,
      render: (_, record) => (
        <Button type="link" size="small" icon={<EyeOutlined />} onClick={() => showDetail(record)}>
          详情
        </Button>
      ),
    },
  ];

  return (
    <div>
      <Card>
        <Space>
          <Button type="primary" icon={<ReloadOutlined />} onClick={fetchData} loading={loading}>
            刷新
          </Button>
        </Space>
      </Card>

      <Card title={`推送日志 (共 ${total} 条)`} style={{ marginTop: 16 }}>
        <Table
          columns={columns}
          dataSource={data}
          rowKey="id"
          loading={loading}
          pagination={{
            current: page,
            pageSize,
            total,
            showSizeChanger: true,
            showQuickJumper: true,
            showTotal: (t) => `共 ${t} 条`,
            onChange: (p, ps) => {
              setPage(p);
              setPageSize(ps);
            },
          }}
        />
      </Card>

      <Modal
        title="推送日志详情"
        open={detailVisible}
        onCancel={() => setDetailVisible(false)}
        footer={[
          <Button key="close" onClick={() => setDetailVisible(false)}>
            关闭
          </Button>,
        ]}
      >
        {selectedRecord && (
          <Descriptions bordered column={2}>
            <Descriptions.Item label="推送时间" span={2}>
              {dayjs(selectedRecord.push_time).format('YYYY-MM-DD HH:mm:ss')}
            </Descriptions.Item>
            <Descriptions.Item label="推送状态">
              <Badge
                status={selectedRecord.success ? 'success' : 'error'}
                text={selectedRecord.success ? '成功' : '失败'}
              />
            </Descriptions.Item>
            <Descriptions.Item label="最低推送级别">
              <Tag
                color={
                  ALERT_LEVEL_MAP[selectedRecord.min_level as keyof typeof ALERT_LEVEL_MAP]?.color
                }
              >
                {ALERT_LEVEL_MAP[selectedRecord.min_level as keyof typeof ALERT_LEVEL_MAP]?.label ||
                  selectedRecord.min_level}
              </Tag>
            </Descriptions.Item>
            <Descriptions.Item label="总检测项数">
              {selectedRecord.total_items} 项
            </Descriptions.Item>
            <Descriptions.Item label="实际推送项数">
              {selectedRecord.pushed_items} 项
            </Descriptions.Item>
            {selectedRecord.error_message && (
              <Descriptions.Item label="错误信息" span={2}>
                <span style={{ color: '#cf1322' }}>{selectedRecord.error_message}</span>
              </Descriptions.Item>
            )}
          </Descriptions>
        )}
      </Modal>
    </div>
  );
}

export default Logs;
