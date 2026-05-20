import React, { useState, useEffect } from 'react';
import {
  Card,
  Form,
  Input,
  InputNumber,
  Button,
  message,
  Space,
  Divider,
  List,
  Tag,
  Popconfirm,
  Modal,
  Descriptions,
  Tabs,
  Typography,
} from 'antd';
import {
  SaveOutlined,
  ReloadOutlined,
  PlusOutlined,
  DeleteOutlined,
  HistoryOutlined,
  EyeOutlined,
} from '@ant-design/icons';
import yaml from 'yaml';
import dayjs from 'dayjs';
import { api } from '../services/api';

const { TextArea } = Input;
const { Title, Text } = Typography;

interface TLSConfig {
  host: string;
  port?: number;
  name?: string;
}

interface DomainConfig {
  domain: string;
  name?: string;
}

interface K8sConfig {
  name: string;
  kubeconfig?: string;
  context?: string;
}

interface ConfigForm {
  thresholds: {
    critical: number;
    urgent: number;
    warning: number;
    notice: number;
  };
  feishu: {
    webhook_url: string;
    secret: string;
    min_level: string;
  };
  tls: {
    timeout: number;
    targets: TLSConfig[];
  };
  kubernetes: {
    clusters: K8sConfig[];
  };
  domains: {
    targets: DomainConfig[];
  };
}

function Config(): React.ReactElement {
  const [loading, setLoading] = useState(false);
  const [config, setConfig] = useState<ConfigForm | null>(null);
  const [form] = Form.useForm<ConfigForm>();
  const [activeTab, setActiveTab] = useState('form');
  const [yamlContent, setYamlContent] = useState('');
  const [versions, setVersions] = useState<Array<{ id: number; version_time: string; comment: string | null }>>([]);
  const [versionDetailVisible, setVersionDetailVisible] = useState(false);
  const [selectedVersionId, setSelectedVersionId] = useState<number | null>(null);

  const fetchConfig = async () => {
    setLoading(true);
    try {
      const data = (await api.getConfig()) as unknown as ConfigForm;
      setConfig(data);
      form.setFieldsValue(data);
      setYamlContent(yaml.stringify(data, { indent: 2 }));
    } catch (error) {
      message.error(`获取配置失败: ${error instanceof Error ? error.message : '未知错误'}`);
    } finally {
      setLoading(false);
    }
  };

  const fetchVersions = async () => {
    try {
      const response = await api.getConfigVersions({ limit: 20 });
      setVersions(response.items);
    } catch (error) {
      console.error('获取版本历史失败:', error);
    }
  };

  useEffect(() => {
    fetchConfig();
    fetchVersions();
  }, []);

  const handleSave = async (values: ConfigForm) => {
    setLoading(true);
    try {
      await api.updateConfig(values as unknown as Record<string, unknown>);
      message.success('配置保存成功');
      fetchConfig();
      fetchVersions();
    } catch (error) {
      message.error(`保存配置失败: ${error instanceof Error ? error.message : '未知错误'}`);
    } finally {
      setLoading(false);
    }
  };

  const handleYamlSave = async () => {
    setLoading(true);
    try {
      const parsedConfig = yaml.parse(yamlContent) as ConfigForm;
      await api.updateConfig(parsedConfig as unknown as Record<string, unknown>);
      message.success('配置保存成功');
      fetchConfig();
      fetchVersions();
    } catch (error) {
      message.error(
        `保存配置失败: ${error instanceof Error ? error.message : 'YAML 格式错误'}`
      );
    } finally {
      setLoading(false);
    }
  };

  const showVersionDetail = (id: number) => {
    setSelectedVersionId(id);
    setVersionDetailVisible(true);
  };

  return (
    <div>
      <Card>
        <Tabs
          activeKey={activeTab}
          onChange={setActiveTab}
          items={[
            {
              key: 'form',
              label: '表单配置',
              children: (
                <Form
                  form={form}
                  layout="vertical"
                  onFinish={handleSave}
                  initialValues={config || undefined}
                >
                  <Title level={4}>告警阈值</Title>
                  <Form.List name={['thresholds']}>
                    {() => (
                      <Card size="small">
                        <Space wrap size="large">
                          <Form.Item
                            label="已过期 (天)"
                            name={['thresholds', 'critical']}
                            rules={[{ required: true, message: '请输入' }]}
                          >
                            <InputNumber min={-365} max={0} />
                          </Form.Item>
                          <Form.Item
                            label="紧急 (≤ 天)"
                            name={['thresholds', 'urgent']}
                            rules={[{ required: true, message: '请输入' }]}
                          >
                            <InputNumber min={1} max={365} />
                          </Form.Item>
                          <Form.Item
                            label="警告 (≤ 天)"
                            name={['thresholds', 'warning']}
                            rules={[{ required: true, message: '请输入' }]}
                          >
                            <InputNumber min={1} max={365} />
                          </Form.Item>
                          <Form.Item
                            label="注意 (≤ 天)"
                            name={['thresholds', 'notice']}
                            rules={[{ required: true, message: '请输入' }]}
                          >
                            <InputNumber min={1} max={365} />
                          </Form.Item>
                        </Space>
                      </Card>
                    )}
                  </Form.List>

                  <Divider />

                  <Title level={4}>飞书推送配置</Title>
                  <Card size="small">
                    <Form.Item
                      label="Webhook URL"
                      name={['feishu', 'webhook_url']}
                      help="飞书群机器人 Webhook 地址"
                    >
                      <Input.Password placeholder="https://open.feishu.cn/open-apis/bot/v2/hook/..." />
                    </Form.Item>
                    <Form.Item
                      label="签名密钥"
                      name={['feishu', 'secret']}
                      help="飞书机器人签名校验密钥（可选）"
                    >
                      <Input.Password placeholder="留空则不校验签名" />
                    </Form.Item>
                    <Form.Item
                      label="最低推送级别"
                      name={['feishu', 'min_level']}
                      help="仅推送达到此级别及以上的告警"
                    >
                      <Input placeholder="warning" />
                    </Form.Item>
                  </Card>

                  <Divider />

                  <Title level={4}>TLS/HTTPS 证书检测</Title>
                  <Form.List name={['tls', 'targets']}>
                    {(fields, { add, remove }) => (
                      <Card size="small">
                        <Form.Item
                          label="连接超时 (秒)"
                          name={['tls', 'timeout']}
                          style={{ marginBottom: 16 }}
                        >
                          <InputNumber min={1} max={60} />
                        </Form.Item>

                        <List
                          size="small"
                          header={
                            <Space>
                              <Text strong>TLS 目标列表</Text>
                              <Button
                                type="dashed"
                                icon={<PlusOutlined />}
                                size="small"
                                onClick={() => add({ host: '', port: 443, name: '' })}
                              >
                                添加
                              </Button>
                            </Space>
                          }
                          bordered
                          dataSource={fields}
                          renderItem={(field) => (
                            <List.Item
                              actions={[
                                <Popconfirm
                                  title="确定删除这个目标吗？"
                                  onConfirm={() => remove(field.name)}
                                  okText="确定"
                                  cancelText="取消"
                                >
                                  <Button type="link" danger size="small" icon={<DeleteOutlined />}>
                                    删除
                                  </Button>
                                </Popconfirm>,
                              ]}
                            >
                              <Space wrap>
                                <Form.Item
                                  name={[field.name, 'name']}
                                  label="名称"
                                  style={{ marginBottom: 0 }}
                                >
                                  <Input placeholder="显示名称" style={{ width: 120 }} />
                                </Form.Item>
                                <Form.Item
                                  name={[field.name, 'host']}
                                  label="主机"
                                  style={{ marginBottom: 0 }}
                                  rules={[{ required: true, message: '必填' }]}
                                >
                                  <Input placeholder="example.com" style={{ width: 180 }} />
                                </Form.Item>
                                <Form.Item
                                  name={[field.name, 'port']}
                                  label="端口"
                                  style={{ marginBottom: 0 }}
                                >
                                  <InputNumber
                                    min={1}
                                    max={65535}
                                    placeholder="443"
                                    style={{ width: 80 }}
                                  />
                                </Form.Item>
                              </Space>
                            </List.Item>
                          )}
                        />
                      </Card>
                    )}
                  </Form.List>

                  <Divider />

                  <Title level={4}>域名到期检测</Title>
                  <Form.List name={['domains', 'targets']}>
                    {(fields, { add, remove }) => (
                      <Card size="small">
                        <List
                          size="small"
                          header={
                            <Space>
                              <Text strong>域名列表</Text>
                              <Button
                                type="dashed"
                                icon={<PlusOutlined />}
                                size="small"
                                onClick={() => add({ domain: '', name: '' })}
                              >
                                添加
                              </Button>
                            </Space>
                          }
                          bordered
                          dataSource={fields}
                          renderItem={(field) => (
                            <List.Item
                              actions={[
                                <Popconfirm
                                  title="确定删除这个域名吗？"
                                  onConfirm={() => remove(field.name)}
                                  okText="确定"
                                  cancelText="取消"
                                >
                                  <Button type="link" danger size="small" icon={<DeleteOutlined />}>
                                    删除
                                  </Button>
                                </Popconfirm>,
                              ]}
                            >
                              <Space wrap>
                                <Form.Item
                                  name={[field.name, 'name']}
                                  label="名称"
                                  style={{ marginBottom: 0 }}
                                >
                                  <Input placeholder="显示名称" style={{ width: 120 }} />
                                </Form.Item>
                                <Form.Item
                                  name={[field.name, 'domain']}
                                  label="域名"
                                  style={{ marginBottom: 0 }}
                                  rules={[{ required: true, message: '必填' }]}
                                >
                                  <Input placeholder="example.com" style={{ width: 200 }} />
                                </Form.Item>
                              </Space>
                            </List.Item>
                          )}
                        />
                      </Card>
                    )}
                  </Form.List>

                  <Divider />

                  <Form.Item>
                    <Space>
                      <Button type="primary" htmlType="submit" loading={loading} icon={<SaveOutlined />}>
                        保存配置
                      </Button>
                      <Button icon={<ReloadOutlined />} onClick={fetchConfig} loading={loading}>
                        重新加载
                      </Button>
                    </Space>
                  </Form.Item>
                </Form>
              ),
            },
            {
              key: 'yaml',
              label: 'YAML 编辑',
              children: (
                <div>
                  <Text type="secondary" style={{ marginBottom: 16, display: 'block' }}>
                    直接编辑 YAML 配置文件。请确保格式正确。
                  </Text>
                  <TextArea
                    value={yamlContent}
                    onChange={(e) => setYamlContent(e.target.value)}
                    rows={30}
                    style={{ fontFamily: 'Consolas, Monaco, monospace', fontSize: 13 }}
                  />
                  <div style={{ marginTop: 16 }}>
                    <Space>
                      <Button type="primary" onClick={handleYamlSave} loading={loading} icon={<SaveOutlined />}>
                        保存配置
                      </Button>
                      <Button icon={<ReloadOutlined />} onClick={fetchConfig} loading={loading}>
                        重新加载
                      </Button>
                    </Space>
                  </div>
                </div>
              ),
            },
            {
              key: 'history',
              label: (
                <span>
                  <HistoryOutlined /> 版本历史
                </span>
              ),
              children: (
                <Card size="small">
                  <List
                    dataSource={versions}
                    renderItem={(item) => (
                      <List.Item
                        actions={[
                          <Button
                            type="link"
                            size="small"
                            icon={<EyeOutlined />}
                            onClick={() => showVersionDetail(item.id)}
                          >
                            查看
                          </Button>,
                        ]}
                      >
                        <List.Item.Meta
                          title={
                            <Space>
                              <Tag color="blue">版本 #{item.id}</Tag>
                              <Text type="secondary">
                                {dayjs(item.version_time).format('YYYY-MM-DD HH:mm:ss')}
                              </Text>
                            </Space>
                          }
                          description={item.comment || '无备注'}
                        />
                      </List.Item>
                    )}
                  />
                </Card>
              ),
            },
          ]}
        />
      </Card>

      <Modal
        title="配置版本详情"
        open={versionDetailVisible}
        onCancel={() => setVersionDetailVisible(false)}
        footer={[
          <Button key="close" onClick={() => setVersionDetailVisible(false)}>
            关闭
          </Button>,
        ]}
        width={800}
      >
        {selectedVersionId && (
          <Descriptions bordered column={1}>
            <Descriptions.Item label="版本 ID">{selectedVersionId}</Descriptions.Item>
            <Descriptions.Item label="创建时间">
              {versions.find((v) => v.id === selectedVersionId)?.version_time
                ? dayjs(versions.find((v) => v.id === selectedVersionId)!.version_time).format(
                    'YYYY-MM-DD HH:mm:ss'
                  )
                : '-'}
            </Descriptions.Item>
            <Descriptions.Item label="备注">
              {versions.find((v) => v.id === selectedVersionId)?.comment || '无'}
            </Descriptions.Item>
          </Descriptions>
        )}
      </Modal>
    </div>
  );
}

export default Config;
