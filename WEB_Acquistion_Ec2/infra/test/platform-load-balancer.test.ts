import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import { PLATFORM_API_PORT } from '../lib/config/constants';
import { PlatformLoadBalancer } from '../lib/constructs/l3/platform-load-balancer';

test('PlatformLoadBalancer creates ALB and accepts service targets', () => {
  const app = new cdk.App();
  const stack = new cdk.Stack(app, 'PlatformLoadBalancerStack');
  const vpc = new ec2.Vpc(stack, 'Vpc', { maxAzs: 1 });
  const cluster = new ecs.Cluster(stack, 'Cluster', { vpc });
  const taskDefinition = new ecs.FargateTaskDefinition(stack, 'TaskDef', {
    family: 'platformloadbalancerstack-platform-api',
    cpu: 256,
    memoryLimitMiB: 512,
  });
  taskDefinition.addContainer('Container', {
    image: ecs.ContainerImage.fromRegistry('public.ecr.aws/docker/library/nginx:latest'),
    portMappings: [
      {
        containerPort: PLATFORM_API_PORT,
      },
    ],
  });
  const service = new ecs.FargateService(stack, 'Service', {
    cluster,
    taskDefinition,
    minHealthyPercent: 50,
    serviceName: 'platform-api',
  });
  const loadBalancer = new PlatformLoadBalancer(stack, 'LoadBalancer', {
    certificateArn: 'arn:aws:acm:us-east-1:123456789012:certificate/test-certificate',
    loadBalancerName: 'platform-lb',
    vpc,
  });
  loadBalancer.addService('PlatformApiTarget', {
    service,
    containerPort: PLATFORM_API_PORT,
    healthCheckPath: '/health',
  });

  const template = Template.fromStack(stack);

  template.resourceCountIs('AWS::ElasticLoadBalancingV2::LoadBalancer', 1);
  template.resourceCountIs('AWS::ElasticLoadBalancingV2::Listener', 2);
  template.hasResourceProperties('AWS::ElasticLoadBalancingV2::LoadBalancer', {
    Name: 'platform-lb',
    LoadBalancerAttributes: Match.arrayWith([
      {
        Key: 'idle_timeout.timeout_seconds',
        Value: '600',
      },
    ]),
    Scheme: 'internal',
  });
  template.hasResourceProperties('AWS::ElasticLoadBalancingV2::Listener', {
    Port: 80,
    Protocol: 'HTTP',
    DefaultActions: [
      {
        RedirectConfig: {
          Port: '443',
          Protocol: 'HTTPS',
          StatusCode: 'HTTP_301',
        },
        Type: 'redirect',
      },
    ],
  });
  template.hasResourceProperties('AWS::ElasticLoadBalancingV2::Listener', {
    Certificates: [
      {
        CertificateArn: 'arn:aws:acm:us-east-1:123456789012:certificate/test-certificate',
      },
    ],
    Port: 443,
    Protocol: 'HTTPS',
  });
  template.hasResourceProperties('AWS::EC2::SecurityGroup', {
    SecurityGroupIngress: Match.arrayWith([
      {
        CidrIp: '10.121.160.0/20',
        Description: 'Allow Scraper Troy HTTP clients',
        FromPort: 80,
        IpProtocol: 'tcp',
        ToPort: 80,
      },
      {
        CidrIp: '10.121.160.0/20',
        Description: 'Allow Scraper Troy HTTPS clients',
        FromPort: 443,
        IpProtocol: 'tcp',
        ToPort: 443,
      },
    ]),
  });
});
