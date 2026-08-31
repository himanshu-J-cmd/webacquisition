import * as cdk from 'aws-cdk-lib';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as sns from 'aws-cdk-lib/aws-sns';
import { Construct } from 'constructs';
import { EGRESS_PROXY_PORT, REDIS_PORT, SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS } from '../../config/constants';
import { EcsServiceConstruct } from '../l2/ecs-service';
import { serviceContainerImage } from '../l2/service-image';

export interface DomainRateLimitOptions {
  requests_per_second: number;
  burst: number;
}

export interface EgressProxyProps {
  cluster: ecs.Cluster;
  allowedDomains: string[];
  domainRateLimits: Record<string, DomainRateLimitOptions>;
  redisSecurityGroup: ec2.ISecurityGroup;
  redisUrl: string;
  serviceConnectNamespace: string;
  serviceName: string;
  vpcSubnets?: ec2.SubnetSelection;
  alertTopic?: sns.ITopic;
}

export class EgressProxy extends Construct {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: EgressProxyProps) {
    super(scope, id);

    this.serviceConstruct = new EcsServiceConstruct(this, 'EgressProxy', {
      cluster: props.cluster,
      serviceName: props.serviceName,
      image: serviceContainerImage('egress_proxy'),
      containerPort: EGRESS_PROXY_PORT,
      environment: {
        ENVIRONMENT: 'production',
        REDIS_URL: props.redisUrl,
        LISTEN_PORT: String(EGRESS_PROXY_PORT),
        DOMAIN_RATE_LIMITS: JSON.stringify(props.domainRateLimits),
        ALLOWED_DOMAINS: JSON.stringify(props.allowedDomains),
        AWS_REGION: cdk.Stack.of(this).region,
        ...(props.alertTopic ? { ALERT_SNS_TOPIC_ARN: props.alertTopic.topicArn } : {}),
      },
      vpcSubnets: props.vpcSubnets,
      cpu: 256,
      memoryLimitMiB: 512,
      containerHealthCheckCommand: ['CMD-SHELL', `curl -fsS --max-time 5 http://127.0.0.1:${EGRESS_PROXY_PORT}/ >/dev/null`],
      serviceConnect: {
        advertise: true,
        namespace: props.serviceConnectNamespace,
        idleTimeout: cdk.Duration.seconds(SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS),
      },
    });

    props.redisSecurityGroup.addIngressRule(this.serviceConstruct.securityGroup, ec2.Port.tcp(REDIS_PORT), 'Egress proxy Redis access');

    props.alertTopic?.grantPublish(this.serviceConstruct);
  }
}
